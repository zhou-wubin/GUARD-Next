"""后台管理台接口：/api/admin/*，运营及以上可用；用户管理只给管理员。"""

import time
from datetime import datetime, timedelta

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.orm import Session

from ..db import get_session, utcnow
from ..models import Alert, Article, AuditLog, CorrectionSuggestion, Event, FetchRun, LlmUsage, LoginEvent, Source, User
from ..pipeline.alerts import webhook_payload
from ..pipeline.fetchers import FETCHERS, PoliteClient
from .. import taxonomy as tx
from ..pipeline.labeler import apply_preset, rule_label
from ..pipeline.llm import estimate_cost, make_llm_labeler
from ..pipeline.runner import run_pipeline
from ..schemas import SourceIn
from ..services import audit, auth, jobs, quality, taxonomy_store
from ..services import settings as config_store
from ..services.relabel import relabel
from .auth_routes import user_out
from ..models import ClientServiceRequest
from .deps import require

router = APIRouter(prefix="/api/admin", dependencies=[Depends(require("operator"))])
DB = Depends(get_session)
ADMIN = Depends(require("admin"))
OPERATOR = Depends(require("operator"))


def source_out(s: Source) -> dict:
    return {c: getattr(s, c) for c in (
        "id", "name", "kind", "url", "query", "language", "credibility", "country_hint", "list_selector",
        "link_pattern", "fetch_full_text", "enabled", "public_listing", "interval_min", "last_status", "last_error", "last_count",
    )} | {"last_fetched_at": s.last_fetched_at.isoformat() if s.last_fetched_at else None}


def run_out(r: FetchRun) -> dict:
    return {c: getattr(r, c) for c in (
        "id", "trigger", "status", "sources", "fetched", "new_articles", "relevant", "new_events",
        "updated_events", "new_relations", "new_alerts", "llm_calls", "errors",
    )} | {"started_at": r.started_at.isoformat(), "finished_at": r.finished_at.isoformat() if r.finished_at else None}


def _usage_out(row: LlmUsage) -> dict:
    tokens = {"input": row.input_tokens, "output": row.output_tokens, "cache_write": row.cache_write_tokens,
              "cache_read": row.cache_read_tokens}
    cost = estimate_cost(row.model, tokens)
    return {"day": row.day.isoformat(), "provider": row.provider, "model": row.model, "calls": row.calls,
            "failures": row.failures, "tokens": tokens, "cost_usd": round(cost, 4) if cost is not None else None}


# ---------------------------------------------------------------- 概览
@router.get("/overview")
def overview(session: Session = DB):
    now = utcnow()
    day_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    sources = session.scalars(select(Source)).all()
    last_schedule = session.scalars(select(FetchRun).where(FetchRun.trigger == "schedule")
                                    .order_by(FetchRun.id.desc()).limit(1)).first()
    usage = [_usage_out(r) for r in session.scalars(select(LlmUsage).where(LlmUsage.day == now.date())).all()]
    cfg = config_store.get_all(session)
    return {
        "service_counts": dict(session.execute(select(ClientServiceRequest.status, func.count())
                                .group_by(ClientServiceRequest.status)).all()),
        "sources": {"total": len(sources), "enabled": sum(s.enabled for s in sources),
                    "error": sum(1 for s in sources if s.enabled and s.last_status == "error")},
        "today": {
            "articles": session.scalar(select(func.count(Article.id)).where(Article.fetched_at >= day_start)),
            "relevant": session.scalar(select(func.count(Article.id)).where(Article.fetched_at >= day_start,
                                                                             Article.relevant.is_(True))),
            "events": session.scalar(select(func.count(Event.id)).where(Event.first_seen_at >= day_start)),
            "alerts": session.scalar(select(func.count(Alert.id)).where(Alert.created_at >= day_start)),
        },
        "llm": {"enabled": cfg["llm_enabled"], "provider": cfg["llm_provider"], "daily_limit": cfg["llm_daily_limit"],
                "calls": sum(u["calls"] for u in usage), "failures": sum(u["failures"] for u in usage),
                "cost_usd": round(sum(u["cost_usd"] or 0 for u in usage), 4)},
        "push": {"configured": bool(cfg["webhook_url"]), "kinds": cfg["push_kinds"]},
        "worker": {"last_scheduled_run": last_schedule.started_at.isoformat() if last_schedule else None,
                   "stale": last_schedule is None or now - last_schedule.started_at > timedelta(hours=2)},
        "job": jobs.status(),
        "last_runs": [run_out(r) for r in session.scalars(select(FetchRun).order_by(FetchRun.id.desc()).limit(5))],
    }


@router.get("/usage")
def usage(session: Session = DB, days: int = Query(14, le=90)):
    since = utcnow().date() - timedelta(days=days - 1)
    rows = session.scalars(select(LlmUsage).where(LlmUsage.day >= since).order_by(LlmUsage.day.desc())).all()
    return [_usage_out(r) for r in rows]


# ---------------------------------------------------------------- 信源
@router.get("/sources")
def list_sources(session: Session = DB):
    return [source_out(s) for s in session.scalars(select(Source).order_by(Source.id)).all()]


@router.post("/sources", status_code=201)
def create_source(body: SourceIn, session: Session = DB, user: User = OPERATOR):
    s = Source(**body.model_dump())
    session.add(s)
    session.flush()
    audit.record(session, user, "source.create", "source", s.id, f"新增信源「{s.name}」", None, body.model_dump())
    session.commit()
    return source_out(s)


@router.put("/sources/{source_id}")
def update_source(source_id: int, body: SourceIn, session: Session = DB, user: User = OPERATOR):
    s = session.get(Source, source_id) or _missing()
    before = {k: getattr(s, k) for k in body.model_dump()}
    for key, value in body.model_dump().items():
        setattr(s, key, value)
    changed = [k for k, v in body.model_dump().items() if before[k] != v]
    audit.record(session, user, "source.update", "source", s.id, f"修改信源「{s.name}」：{'、'.join(changed) or '无变化'}",
                 {k: before[k] for k in changed}, {k: getattr(s, k) for k in changed})
    session.commit()
    return source_out(s)


@router.delete("/sources/{source_id}", status_code=204)
def delete_source(source_id: int, session: Session = DB, user: User = OPERATOR):
    s = session.get(Source, source_id) or _missing()
    audit.record(session, user, "source.delete", "source", s.id, f"删除信源「{s.name}」", source_out(s) | {"last_fetched_at": None}, None)
    session.delete(s)
    session.commit()


@router.post("/sources/{source_id}/test")
def test_source(source_id: int, session: Session = DB):
    """只抓列表并用规则打标预览，不入库、不抓原文。"""
    s = session.get(Source, source_id) or _missing()
    taxonomy_store.ensure_fresh(session)
    try:
        with PoliteClient() as client:
            items = FETCHERS[s.kind](client, s)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:500], "items": []}
    preview = []
    for item in items[:20]:
        labels = apply_preset(rule_label(item.title, item.summary, item.published_at, s.country_hint), item.preset)
        preview.append({"title": item.title, "url": item.url, "relevant": labels.relevant,
                        "countries": labels.countries, "risk_tags": labels.risk_tags, "kind": labels.kind,
                        "opp_stage": labels.opp_stage, "opp_deadline": labels.opp_deadline,
                        "opp_amount": labels.opp_amount, "china_related": labels.china_related})
    return {"ok": True, "count": len(items), "items": preview}


@router.get("/articles")
def list_articles(source_id: int | None = None, q: str = "", offset: int = Query(0, ge=0), session: Session = DB):
    query = select(Article.id, Article.title, Article.url, Article.domain, Article.language, Article.labels,
                   Article.published_at, Article.fetched_at, Article.relevant, Source.name.label("source"))
    query = query.outerjoin(Source, Source.id == Article.source_id)
    if source_id is not None:
        query = query.where(Article.source_id == source_id)
    if term := q.strip():
        query = query.where(or_(Article.title.icontains(term, autoescape=True),
                                Article.labels["title_zh"].as_string().icontains(term, autoescape=True)))
    total = session.scalar(select(func.count()).select_from(query.order_by(None).subquery()))
    rows = session.execute(query.order_by(Article.fetched_at.desc(), Article.id.desc()).offset(offset).limit(20))
    return {"total": total, "items": [
        {"id": row.id, "title": row.title, "title_zh": (row.labels or {}).get("title_zh", ""),
         "url": row.url, "domain": row.domain, "source": row.source, "language": row.language,
         "published_at": row.published_at.isoformat() if row.published_at else None,
         "fetched_at": row.fetched_at.isoformat(), "relevant": row.relevant}
        for row in rows
    ]}


@router.get("/articles/{article_id}")
def get_article(article_id: int, session: Session = DB):
    article = session.get(Article, article_id) or _missing()
    labels = article.labels or {}
    return {"id": article.id, "title": article.title, "summary": article.summary, "content": article.content,
            "title_zh": labels.get("title_zh", ""), "summary_zh": labels.get("summary_zh", ""),
            "url": article.url, "domain": article.domain, "language": article.language,
            "source": article.source.name if article.source else None,
            "published_at": article.published_at.isoformat() if article.published_at else None,
            "fetched_at": article.fetched_at.isoformat()}


@router.post("/articles/{article_id}/chinese")
def generate_article_chinese(article_id: int, session: Session = DB):
    article = session.get(Article, article_id) or _missing()
    labels = article.labels or {}
    if article.language == "zh" or (
        labels.get("title_zh") and (labels.get("summary_zh") or not (article.content or article.summary))
    ):
        return get_article(article_id, session)
    try:
        labeler = make_llm_labeler(session=session)
    except ValueError as exc:
        raise HTTPException(503, str(exc)) from None
    if labeler.exhausted:
        raise HTTPException(429, "今日模型调用已达上限")
    title, body, published = article.title, article.content or article.summary, article.published_at
    source = article.source.name if article.source else article.domain
    session.rollback()
    result = labeler.label(title=title, body=body, source_name=source, published_at=published,
                           base=rule_label(title, body, published))
    if result is None or not result.title_zh:
        raise HTTPException(502, "未生成中文标题，请到大模型配置检查连接后重试")
    article = session.get(Article, article_id) or _missing()
    labels = article.labels or {}
    article.labels = labels | {"title_zh": labels.get("title_zh") or result.title_zh,
                               "summary_zh": labels.get("summary_zh") or (result.summary_zh if body else "")}
    session.commit()
    return get_article(article_id, session)


def _missing():
    raise HTTPException(404, "不存在")


# ---------------------------------------------------------------- 采集与任务
@router.post("/pipeline/run", status_code=202)
def trigger_pipeline(force: bool = True, source_id: int | None = None, session: Session = DB, user: User = OPERATOR):
    started = jobs.start("采集", lambda: run_pipeline(trigger="manual", force=force,
                                                     source_ids=[source_id] if source_id else None))
    if started:
        audit.record(session, user, "pipeline.run", "pipeline", source_id or "all", "手动触发采集")
        session.commit()
    return {"started": started, "message": "" if started else f"「{jobs.status()['running']}」正在运行，请稍后"}


@router.get("/pipeline/runs")
def list_runs(session: Session = DB, limit: int = Query(20, le=100)):
    runs = session.scalars(select(FetchRun).order_by(FetchRun.id.desc()).limit(limit)).all()
    return {"job": jobs.status(), "items": [run_out(r) for r in runs]}


class RelabelIn(BaseModel):
    use_llm: bool = True
    force_llm: bool = False


@router.post("/relabel/preview")
def relabel_preview(body: RelabelIn):
    try:
        return relabel(dry_run=True, use_llm=body.use_llm, force_llm=body.force_llm)
    except RuntimeError as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/relabel", status_code=202)
def relabel_run(body: RelabelIn, session: Session = DB, user: User = OPERATOR):
    started = jobs.start("重新打标", lambda: relabel(use_llm=body.use_llm, force_llm=body.force_llm))
    if started:
        audit.record(session, user, "relabel.run", "pipeline", "relabel",
                     f"重新打标（{'调用大模型' if body.use_llm else '不调用大模型'}{'，已有大模型标签也重打' if body.force_llm else ''}）",
                     None, body.model_dump())
        session.commit()
    return {"started": started, "message": "" if started else f"「{jobs.status()['running']}」正在运行，请稍后"}


@router.get("/jobs")
def job_status():
    return jobs.status()


# ---------------------------------------------------------------- 配置
@router.get("/settings/{group}")
def get_settings_group(group: str, session: Session = DB):
    if group not in {s.group for s in config_store.SPECS.values()}:
        raise HTTPException(404, "没有这组配置")
    return config_store.public(session, group)


@router.put("/settings/{group}")
def put_settings_group(group: str, changes: dict, session: Session = DB, user: User = Depends(require("operator"))):
    keys = {k for k, s in config_store.SPECS.items() if s.group == group}
    if not keys or set(changes) - keys:
        raise HTTPException(400, "包含不属于这组的配置项")
    keys = [k for k, v in changes.items() if not (config_store.SPECS[k].secret and v is None)]
    before = audit.settings_snapshot(session, keys)
    try:
        config_store.update(session, changes, user=user.username)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    after = audit.settings_snapshot(session, keys)
    if before != after or after["secrets"]:
        audit.record(session, user, "settings.update", "settings", group, audit.settings_summary(group, before, after),
                     before, after)
    session.commit()
    config_store.invalidate()
    return config_store.public(session, group)


class ResetIn(BaseModel):
    keys: list[str]


@router.post("/settings/{group}/reset")
def reset_settings_group(group: str, body: ResetIn, session: Session = DB, user: User = OPERATOR):
    keys = {k for k, s in config_store.SPECS.items() if s.group == group}
    if not keys or set(body.keys) - keys:
        raise HTTPException(400, "包含不属于这组的配置项")
    before = audit.settings_snapshot(session, body.keys)
    config_store.reset(session, body.keys)
    after = audit.settings_snapshot(session, body.keys)
    audit.record(session, user, "settings.reset", "settings", group,
                 "恢复默认 · " + audit.settings_summary(group, before, after), before, after)
    session.commit()
    config_store.invalidate()
    return config_store.public(session, group)


@router.post("/settings/llm/test")
def test_llm(session: Session = DB):
    """用一条示例新闻调用一次当前配置的模型（约 0.1 美分），确认 key 和模型可用。"""
    try:
        labeler = make_llm_labeler(session=session)
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300]}
    title = "Residents protest pollution at Chinese-owned quarry in Naivasha, Kenya"
    base = rule_label(title, "", None)
    started = time.monotonic()
    result = labeler.label(title=title, body="NEMA issued a stop order after residents protested dust and noise.",
                           source_name="连接测试", published_at=None, base=base)
    elapsed = round(time.monotonic() - started, 1)
    if result is None:
        return {"ok": False, "error": labeler.last_error or "模型没有返回结果", "seconds": elapsed}
    return {"ok": True, "model": labeler.model, "seconds": elapsed, "title_zh": result.title_zh,
            "country": result.primary_country, "relevant": result.relevant}


@router.post("/settings/push/test")
def test_push(session: Session = DB):
    cfg = config_store.get_all(session)
    if not cfg["webhook_url"]:
        return {"ok": False, "error": "还没有配置 Webhook 地址"}
    sample = Alert(kind="strong", dedup_key="test", title="【测试】GUARD 推送渠道连通性测试",
                   body={"hit": "这是一条测试消息", "tier": "不对应任何真实事件", "action": "收到即说明渠道配置正确"})
    try:
        resp = httpx.post(cfg["webhook_url"], json=webhook_payload(sample, cfg["webhook_format"]), timeout=10)
        resp.raise_for_status()
    except httpx.HTTPError as exc:
        return {"ok": False, "error": str(exc)[:300]}
    return {"ok": True, "status": resp.status_code, "response": resp.text[:200]}


# ---------------------------------------------------------------- 标签体系
class TermsIn(BaseModel):
    added: list[str] = []
    removed: list[str] = []
    meta: dict | None = None


class NewEntryIn(BaseModel):
    key: str
    terms: list[str] = []
    meta: dict | None = None


class TryIn(BaseModel):
    title: str
    body: str = ""
    country_hint: str = ""


def _taxonomy_saved(session: Session) -> dict:
    session.commit()
    taxonomy_store.ensure_fresh(session)  # 本进程立即生效；worker 下次采集前自动加载
    return taxonomy_store.listing(session)


@router.get("/taxonomy")
def get_taxonomy(session: Session = DB):
    taxonomy_store.ensure_fresh(session)
    return taxonomy_store.listing(session) | {"syntax": [
        "中文词条按子串匹配，例如「采石」能命中「采石场」",
        "英文 / 法文 / 葡文按整词匹配，不区分大小写和重音，自动允许复数 s",
        "末尾加 * 按前缀匹配：kidnap* 能命中 kidnapped、kidnapping",
        "? 代表一个任意字母：licen?e 同时命中 licence、license",
        "~ 代表可有可无的空格或连字符：load~shedding 命中 load shedding、load-shedding、loadshedding",
        "同一位置有多个词条可命中时取最长的，所以「南苏丹」不会再算成「苏丹」",
    ]}


@router.post("/taxonomy/try")
def try_taxonomy(body: TryIn, session: Session = DB):
    """用当前词典给一段文字打标，并列出命中的词，方便运营调词。"""
    taxonomy_store.ensure_fresh(session)
    labels = rule_label(body.title, body.body, None, body.country_hint)
    text = f"{body.title}\n{body.body}"
    hits: dict[str, list[str]] = {}

    def collect(group: str, matcher, name=lambda k: k):
        for key, found in matcher.matches(text):
            hits.setdefault(group, [])
            entry = f"{name(key)}：{found}"
            if entry not in hits[group]:
                hits[group].append(entry)

    collect("国家 / 地名", tx.GEO, lambda k: tx.COUNTRY_ZH.get(k[2:], tx.PLACE_ZH.get(k[2:], k[2:])))
    collect("行业", tx.INDUSTRY, lambda k: tx.INDUSTRY_ZH.get(k, k))
    collect("风险标签", tx.RISK, lambda k: tx.RISK_TAG_ZH.get(k, k))
    collect("机会类型", tx.OPPORTUNITY, lambda k: tx.OPPORTUNITY_ZH.get(k, k))
    collect("影响机制", tx.MECHANISM, lambda k: tx.MECHANISM_ZH.get(k, k))
    collect("严重度", tx.SEVERITY, lambda k: tx.SEVERITY_ZH.get(k, k))
    collect("涉中资", tx.CHINA, lambda k: "涉中资")
    collect("机构", tx.ORGS)
    collect("非洲以外地名", tx.FOREIGN, lambda k: "非洲以外")
    return {"labels": labels.to_json(), "hits": hits}


@router.put("/taxonomy/{group}/{key}")
def save_terms(group: str, key: str, body: TermsIn, session: Session = DB, user: User = Depends(require("operator"))):
    before = audit.term_row(session, group, key)
    try:
        taxonomy_store.save(session, group, key, body.added, body.removed, user.username, meta=body.meta)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    after = audit.term_row(session, group, key)
    parts = [f"新增 {'、'.join(body.added)}" if body.added else "", f"移除默认 {'、'.join(body.removed)}" if body.removed else ""]
    audit.record(session, user, "taxonomy.save", "taxonomy", f"{group}|{key}",
                 f"{taxonomy_store.GROUPS.get(group, {}).get('label', group)} / {key}：" + ("；".join(p for p in parts if p) or "恢复为默认"),
                 {"row": before}, {"row": after})
    return _taxonomy_saved(session)


@router.post("/taxonomy/{group}", status_code=201)
def create_entry(group: str, body: NewEntryIn, session: Session = DB, user: User = Depends(require("operator"))):
    try:
        taxonomy_store.save(session, group, body.key, body.terms, [], user.username, meta=body.meta or {}, create=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    audit.record(session, user, "taxonomy.create", "taxonomy", f"{group}|{body.key.strip()}",
                 f"新增{taxonomy_store.GROUPS[group]['label']}条目「{body.key.strip()}」：{'、'.join(body.terms)}",
                 {"row": None}, {"row": audit.term_row(session, group, body.key.strip())})
    return _taxonomy_saved(session)


@router.delete("/taxonomy/{group}/{key}")
def restore_entry(group: str, key: str, session: Session = DB, user: User = OPERATOR):
    before = audit.term_row(session, group, key)
    taxonomy_store.delete(session, group, key)
    if before is not None:
        audit.record(session, user, "taxonomy.delete", "taxonomy", f"{group}|{key}",
                     f"{taxonomy_store.GROUPS.get(group, {}).get('label', group)} / {key}："
                     + ("删除后台新增的条目" if before["is_new"] else "恢复默认"), {"row": before}, {"row": None})
    return _taxonomy_saved(session)


# ---------------------------------------------------------------- 用户与权限（仅管理员）
class UserIn(BaseModel):
    username: str = Field(min_length=1, max_length=50)
    display_name: str = ""
    role: str = "viewer"
    password: str


class UserPatch(BaseModel):
    display_name: str | None = None
    role: str | None = None
    active: bool | None = None


class PasswordReset(BaseModel):
    password: str


def _admin_user_out(u: User) -> dict:
    return user_out(u) | {"active": u.active, "created_at": u.created_at.isoformat(),
                          "last_login_at": u.last_login_at.isoformat() if u.last_login_at else None}


@router.get("/users", dependencies=[ADMIN])
def list_users(session: Session = DB):
    return {"roles": auth.ROLES, "items": [_admin_user_out(u) for u in session.scalars(select(User).order_by(User.id))]}


@router.post("/users", status_code=201)
def create_user(body: UserIn, session: Session = DB, me: User = ADMIN):
    try:
        u = auth.create_user(session, body.username, body.password, body.role, body.display_name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    audit.record(session, me, "user.create", "user", u.id, f"新建账号 {u.username}（{auth.ROLES[u.role]}）")
    session.commit()
    return _admin_user_out(u)


@router.patch("/users/{user_id}")
def update_user(user_id: int, body: UserPatch, session: Session = DB, me: User = ADMIN):
    u = session.get(User, user_id) or _missing()
    if body.role is not None and body.role not in auth.ROLES:
        raise HTTPException(400, f"未知角色：{body.role}")
    if u.id == me.id and ((body.role and body.role != "admin") or body.active is False):
        raise HTTPException(400, "不能降低自己的权限或停用自己，请让另一位管理员操作")
    changes = body.model_dump(exclude_none=True)
    before = {k: getattr(u, k) for k in changes}
    for key, value in changes.items():
        setattr(u, key, value)
    if body.active is False:
        auth.revoke_all(session, u.id)
    desc = {"role": lambda v: f"角色 {auth.ROLES.get(before['role'])} → {auth.ROLES.get(v)}",
            "active": lambda v: "启用" if v else "停用", "display_name": lambda v: f"显示名改为 {v}"}
    audit.record(session, me, "user.update", "user", u.id,
                 f"账号 {u.username}：" + "；".join(desc[k](v) for k, v in changes.items() if before[k] != v), before, changes)
    session.commit()
    return _admin_user_out(u)


@router.post("/users/{user_id}/password")
def reset_password(user_id: int, body: PasswordReset, session: Session = DB, me: User = ADMIN):
    u = session.get(User, user_id) or _missing()
    try:
        auth.validate_password(body.password)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    u.password_hash = auth.hash_password(body.password)
    auth.revoke_all(session, u.id)
    audit.record(session, me, "user.password", "user", u.id, f"重置账号 {u.username} 的密码")
    session.commit()
    return {"ok": True}


@router.get("/logins", dependencies=[ADMIN])
def login_events(session: Session = DB, limit: int = Query(50, le=200)):
    rows = session.scalars(select(LoginEvent).order_by(LoginEvent.id.desc()).limit(limit)).all()
    return [{"username": r.username, "success": r.success, "ip": r.ip, "at": r.at.isoformat()} for r in rows]


# ---------------------------------------------------------------- 数据质量
class ReviewIn(BaseModel):
    note: str = ""


class MergeIn(BaseModel):
    target_id: int
    source_ids: list[int]


class SplitIn(BaseModel):
    event_id: int
    article_ids: list[int]


DATA_DECISIONS = ("event.update", "event.merge", "event.split", "suggestion.accept", "suggestion.reject",
                  "relation.verify", "relation.downgrade", "relation.reject")


@router.get("/quality/summary")
def quality_summary(session: Session = DB):
    return {"pending_suggestions": session.scalar(select(func.count(CorrectionSuggestion.id))
                                                  .where(CorrectionSuggestion.status == "pending")),
            "duplicates": len(quality.duplicate_candidates(session)),
            "locked_events": session.scalar(select(func.count(Event.id)).where(Event.labels_locked.is_(True)))}


@router.get("/quality/suggestions")
def list_suggestions(session: Session = DB, status: str = "pending", limit: int = Query(100, le=500)):
    query = select(CorrectionSuggestion).order_by(CorrectionSuggestion.id.desc()).limit(limit)
    if status != "all":
        query = query.where(CorrectionSuggestion.status == status)
    return [quality.suggestion_out(x) for x in session.scalars(query).all()]


def _review(suggestion_id: int, accept: bool, body: ReviewIn, session: Session, user: User) -> dict:
    sug = session.get(CorrectionSuggestion, suggestion_id) or _missing()
    before = quality.event_snapshot(sug.event, sug.changes)
    try:
        alerts = quality.review_suggestion(session, sug, user, accept, body.note)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    audit.record(session, user, "suggestion.accept" if accept else "suggestion.reject", "event", sug.event_id,
                 f"{'采纳' if accept else '驳回'} {sug.username} 对「{sug.event.title}」的纠错建议"
                 + (f"：{body.note}" if body.note else ""), before, sug.changes if accept else None)
    session.commit()
    return quality.suggestion_out(sug) | {"new_alerts": alerts}


@router.post("/quality/suggestions/{suggestion_id}/accept")
def accept_suggestion(suggestion_id: int, body: ReviewIn, session: Session = DB, user: User = OPERATOR):
    return _review(suggestion_id, True, body, session, user)


@router.post("/quality/suggestions/{suggestion_id}/reject")
def reject_suggestion(suggestion_id: int, body: ReviewIn, session: Session = DB, user: User = OPERATOR):
    return _review(suggestion_id, False, body, session, user)


@router.get("/quality/duplicates")
def list_duplicates(session: Session = DB, days: int = Query(30, le=120)):
    return quality.duplicate_candidates(session, days=days)


@router.post("/quality/merge")
def merge(body: MergeIn, session: Session = DB, user: User = OPERATOR):
    target = session.get(Event, body.target_id) or _missing()
    sources = [session.get(Event, i) for i in body.source_ids]
    if any(x is None for x in sources):
        raise HTTPException(404, "要并入的事件不存在")
    titles = [x.title for x in sources]
    snapshot = {"target": quality.event_snapshot(target), "sources": [quality.event_snapshot(x) | {"id": x.id} for x in sources]}
    try:
        quality.merge_events(session, target, sources)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    audit.record(session, user, "event.merge", "event", target.id,
                 f"把 {'、'.join(f'「{t}」' for t in titles)} 并入「{target.title}」", snapshot, quality.event_snapshot(target))
    session.commit()
    return {"id": target.id, "article_count": target.article_count, "source_count": target.source_count}


@router.post("/quality/split")
def split(body: SplitIn, session: Session = DB, user: User = OPERATOR):
    ev = session.get(Event, body.event_id) or _missing()
    try:
        new = quality.split_event(session, ev, body.article_ids)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    audit.record(session, user, "event.split", "event", ev.id,
                 f"从「{ev.title}」拆出 {len(body.article_ids)} 篇报道，组成新事件「{new.title}」（#{new.id}）",
                 {"event_id": ev.id, "article_ids": body.article_ids}, {"new_event_id": new.id})
    session.commit()
    return {"id": new.id, "title": new.title}


@router.get("/quality/recent")
def recent_decisions(session: Session = DB, limit: int = Query(50, le=200)):
    rows = session.scalars(select(AuditLog).where(AuditLog.action.in_(DATA_DECISIONS))
                           .order_by(AuditLog.id.desc()).limit(limit)).all()
    return [audit.log_out(r) for r in rows]


# ---------------------------------------------------------------- 操作日志
@router.get("/audit")
def list_audit(session: Session = DB, action: str | None = None, username: str | None = None,
               limit: int = Query(50, le=200), offset: int = 0):
    query = select(AuditLog).order_by(AuditLog.id.desc())
    if action:
        query = query.where(AuditLog.action.like(f"{action}%"))
    if username:
        query = query.where(AuditLog.username == username)
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    rows = session.scalars(query.limit(limit).offset(offset)).all()
    users = sorted({u for u in session.scalars(select(AuditLog.username).distinct()).all() if u})
    return {"total": total, "items": [audit.log_out(r) for r in rows], "actions": audit.ACTIONS, "users": users}


@router.post("/audit/{log_id}/revert")
def revert_audit(log_id: int, session: Session = DB, user: User = OPERATOR):
    log = session.get(AuditLog, log_id) or _missing()
    try:
        message = audit.revert(session, log, user)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None
    session.commit()
    config_store.invalidate()
    return {"ok": True, "message": message}


# ---------------------------------------------------------------- 费用与用量
def _day(value) -> str:
    return str(value)[:10]


@router.get("/usage/dashboard")
def usage_dashboard(session: Session = DB, days: int = Query(30, ge=7, le=90)):
    today_ = utcnow().date()
    since = today_ - timedelta(days=days - 1)
    start = datetime.combine(since, datetime.min.time())
    daily = {(since + timedelta(days=i)).isoformat(): {"day": (since + timedelta(days=i)).isoformat(), "articles": 0,
                                                      "relevant": 0, "events": 0, "llm_calls": 0, "llm_failures": 0,
                                                      "cost_usd": 0.0} for i in range(days)}
    art_day = func.date(Article.fetched_at)
    for d, n, rel in session.execute(select(art_day, func.count(Article.id), func.sum(case((Article.relevant.is_(True), 1), else_=0)))
                                     .where(Article.fetched_at >= start).group_by(art_day)).all():
        if _day(d) in daily:
            daily[_day(d)].update(articles=n, relevant=int(rel or 0))
    ev_day = func.date(Event.first_seen_at)
    for d, n in session.execute(select(ev_day, func.count(Event.id)).where(Event.first_seen_at >= start).group_by(ev_day)).all():
        if _day(d) in daily:
            daily[_day(d)]["events"] = n
    by_model: dict[str, dict] = {}
    for row in session.scalars(select(LlmUsage).where(LlmUsage.day >= since)).all():
        u = _usage_out(row)
        day = daily[row.day.isoformat()]
        day["llm_calls"] += row.calls
        day["llm_failures"] += row.failures
        day["cost_usd"] += u["cost_usd"] or 0
        m = by_model.setdefault(row.model, {"model": row.model, "provider": row.provider, "calls": 0, "failures": 0,
                                            "cost_usd": 0.0, "tokens": {"input": 0, "output": 0, "cache_read": 0}})
        m["calls"] += row.calls
        m["failures"] += row.failures
        m["cost_usd"] += u["cost_usd"] or 0
        for k in m["tokens"]:
            m["tokens"][k] += u["tokens"][k]
    series = list(daily.values())
    for d in series:
        d["cost_usd"] = round(d["cost_usd"], 4)
    last7 = series[-7:]
    cost7 = sum(d["cost_usd"] for d in last7)
    cfg = config_store.get_all(session)
    return {
        "days": series,
        "totals": {"today_cost": series[-1]["cost_usd"], "today_calls": series[-1]["llm_calls"],
                   "week_cost": round(cost7, 4), "period_cost": round(sum(d["cost_usd"] for d in series), 4),
                   "period_calls": sum(d["llm_calls"] for d in series),
                   "projected_month": round(cost7 / 7 * 30, 2),
                   "period_articles": sum(d["articles"] for d in series),
                   "period_relevant": sum(d["relevant"] for d in series)},
        "by_model": [m | {"cost_usd": round(m["cost_usd"], 4)} for m in by_model.values()],
        "limit": {"daily_limit": cfg["llm_daily_limit"], "today_calls": series[-1]["llm_calls"]},
        "note": "费用按官网高峰价估算；DeepSeek 非高峰时段实际约为一半。",
    }
