"""一次完整流水线：采集 → 抽取 → 打标 → 聚类 → 匹配 → 告警。"""

import logging
import threading
from datetime import timedelta

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..db import utcnow
from ..models import Alert, Article, Event, FetchRun, Source
from ..services import taxonomy_store
from .alerts import alert_for_relation, alerts_for_follows, push
from .cluster import assign
from .extract import content_hash, extract_html
from .fetchers import FETCHERS, PartialFetch, PoliteClient, RawItem, RobotsDisallowed, domain_of, url_hash
from .labeler import apply_preset, rule_label
from .llm import llm_enabled, make_llm_labeler
from .matcher import match_event

log = logging.getLogger(__name__)
_lock = threading.Lock()
_CHANGE_RANK = {"mention": 0, "development": 1, "created": 2}


def _due(source: Source, now) -> bool:
    return source.last_fetched_at is None or now - source.last_fetched_at >= timedelta(minutes=source.interval_min)


def _wants_full_text(source: Source, item: RawItem, prelim) -> bool:
    if not source.fetch_full_text or len(item.summary) >= 400:
        return False
    if source.kind == "gdelt":
        return True  # GDELT 只给标题
    # 标题 + 摘要已经出现非洲国家和任一信号，才值得再请求一次原文
    return bool(prelim.countries) and (
        bool(prelim.risk_tags) or prelim.kind == "opportunity" or prelim.china_related
        or prelim.industry != "other" or prelim.severity != "watch"
    )


def ingest_item(session: Session, source: Source, item: RawItem, client: PoliteClient,
                labeler, stats: dict) -> tuple[Event, str] | None:
    h = url_hash(item.url)
    existing = session.scalar(select(Article).where(Article.url_hash == h))
    if existing is not None:
        from ..services import procurement_updates
        # Only this official adapter can revise its own structured records. Human edits remain locked.
        if (existing.source_id == source.id and procurement_updates.official(source)
                and existing.labeler != 'human'):
            before = procurement_updates.snapshot(existing, source)
            labels = apply_preset(rule_label(item.title, item.summary, item.published_at, source.country_hint), item.preset)
            candidate = Article(id=existing.id, title=item.title[:500], summary=item.summary, url=existing.url,
                labels=labels.to_json(), labeler=labels.labeler, relevant=labels.relevant,
                published_at=item.published_at, fetched_at=utcnow())
            after = procurement_updates.snapshot(candidate, source)
            if before and after:
                if all(before.get(key) == after.get(key) for key in procurement_updates.FIELDS):
                    return None  # Keep an existing translation when the official content has not changed.
                existing.fetched_at = utcnow()
                existing.title, existing.summary = item.title[:500], item.summary
                existing.published_at, existing.language = item.published_at, item.language
                existing.labels, existing.labeler = labels.to_json(), labels.labeler
                existing.content_hash = content_hash(item.summary)
                procurement_updates.record(session, existing, source, before)
        # A notice revision is not an automatically verified project impact or a new event.
        return None

    if source.kind == 'worldbank' and item.preset:
        from ..api.public import procurement_today
        deadline = item.preset.get('opp_deadline')
        if item.preset.get('opp_stage') == 'tendering' and deadline and deadline < procurement_today().isoformat():
            return None

    title, summary, content = item.title, item.summary, ""
    published, language = item.published_at, item.language
    # 结构化信源（世界银行采购公告）带着国家、截止日期等字段：打标前先覆盖，国家已知才会调用大模型
    prelim = apply_preset(rule_label(title, summary, published, source.country_hint), item.preset)
    if _wants_full_text(source, item, prelim):
        try:
            extracted = extract_html(client.get(item.url).text, item.url)
        except (httpx.HTTPError, RobotsDisallowed) as exc:
            log.debug("原文抓取失败 %s：%s", item.url, exc)
            extracted = None
        if extracted:
            content = extracted["text"]
            title = title or extracted["title"]
            published = published or extracted["published_at"]
            language = language or extracted["language"]

    body = content or summary
    labels = apply_preset(rule_label(title, body, published, source.country_hint), item.preset) if content else prelim
    if labeler and labels.countries and not labeler.exhausted:
        stats["llm_calls"] += 1
        labels = labeler.label(title=title, body=body, source_name=source.name,
                               published_at=published, base=labels) or labels
        labels = apply_preset(labels, item.preset)  # 大模型不能改掉信源给出的截止日期、阶段等

    article = Article(
        source_id=source.id, url=item.url, url_hash=h, domain=domain_of(item.url), title=title[:500],
        summary=summary, content=content, content_hash=content_hash(body), language=language,
        published_at=published, labels=labels.to_json(), labeler=labels.labeler, relevant=labels.relevant,
    )
    session.add(article)
    session.flush()
    from ..services import procurement_updates
    procurement_updates.record(session, article, source)
    stats["new_articles"] += 1
    if not labels.relevant:
        return None
    stats["relevant"] += 1
    return assign(session, article, labels, source)


def process_events(session: Session, changes: dict[int, str]) -> tuple[int, list[Alert]]:
    """对有变化的事件做项目匹配并生成告警。返回 (新建关系数, 新告警)。"""
    new_relations, alerts = 0, []
    for event_id in changes:
        event = session.get(Event, event_id)
        if event is None:
            continue
        for rel, change in match_event(session, event):
            new_relations += change == "created"
            if (alert := alert_for_relation(session, rel)) is not None:
                alerts.append(alert)
        alerts += alerts_for_follows(session, event)
    return new_relations, alerts


def _make_labeler(errors: list, session: Session | None = None):
    with db.SessionLocal() as s:
        if not llm_enabled(session or s):
            return None
    try:
        return make_llm_labeler(session=session)
    except Exception as exc:  # 缺少凭证等，回退规则打标
        errors.append({"source": "大模型打标", "error": f"未启用：{exc}"[:300]})
        return None


def run_pipeline(trigger: str = "manual", source_ids: list[int] | None = None, force: bool = False,
                 client: PoliteClient | None = None, *, source_kind: str | None = None) -> int | None:
    """返回本次 FetchRun 的 id；已有流水线在运行时返回 None。"""
    if not _lock.acquire(blocking=False):
        return None
    try:
        with db.SessionLocal() as session:
            now = utcnow()
            recent = now - timedelta(hours=1)
            if session.scalar(select(FetchRun.id).where(FetchRun.status == "running", FetchRun.started_at >= recent)):
                return None
            if source_kind and not force and not source_ids:
                statuses = session.scalars(select(Source).where(Source.kind == source_kind, Source.enabled.is_(True)))
                if not any(_due(source, now) for source in statuses):
                    return None
            run = FetchRun(trigger=trigger)
            session.add(run)
            session.commit()
            try:
                _execute(session, run, source_ids, force, client, source_kind=source_kind)
            except Exception:
                session.rollback()
                run.status = "error"
                run.finished_at = utcnow()
                run.errors = [{"source": "流水线", "error": "采集任务异常结束"}]
                session.commit()
                raise
            return run.id
    finally:
        _lock.release()


def _execute(session: Session, run: FetchRun, source_ids, force: bool, client: PoliteClient | None,
             *, source_kind: str | None = None) -> None:
    taxonomy_store.ensure_fresh(session)  # worker 进程：后台改过词典就先重新加载
    now = utcnow()
    query = select(Source).where(Source.enabled.is_(True))
    if source_ids:
        query = select(Source).where(Source.id.in_(source_ids))
    if source_kind:
        query = query.where(Source.kind == source_kind)
    sources = [s for s in session.scalars(query).all() if force or source_ids or _due(s, now)]
    errors: list[dict] = []
    stats = {"fetched": 0, "new_articles": 0, "relevant": 0, "llm_calls": 0}
    changes: dict[int, str] = {}
    labeler = _make_labeler(errors)
    own_client = client is None
    client = client or PoliteClient()
    try:
        for source in sources:
            try:
                items = FETCHERS[source.kind](client, source)
                source.last_status, source.last_error, source.last_count = "ok", "", len(items)
            except Exception as exc:
                log.warning("信源 %s 采集失败：%s", source.name, exc)
                items = exc.items if isinstance(exc, PartialFetch) else []
                source.last_status, source.last_error = "error", str(exc)[:500]
                if isinstance(exc, PartialFetch):
                    source.last_count = len(items)
                errors.append({"source": source.name, "error": str(exc)[:300]})
            source.last_fetched_at = utcnow()
            session.commit()
            stats["fetched"] += len(items)
            for item in items:
                try:
                    result = ingest_item(session, source, item, client, labeler, stats)
                    session.commit()
                except Exception as exc:
                    session.rollback()
                    log.exception("处理文章失败 %s", item.url)
                    errors.append({"source": source.name, "error": f"{item.url}：{exc}"[:300]})
                    continue
                if result:
                    event, change = result
                    if _CHANGE_RANK[change] >= _CHANGE_RANK.get(changes.get(event.id, "mention"), 0):
                        changes[event.id] = change
    finally:
        if own_client:
            client.http.close()

    if labeler is not None and labeler.exhausted:
        errors.append({"source": "大模型打标", "error": labeler.last_error or "今日调用已达上限，其余文章用规则打标"})
    new_relations, alerts = process_events(session, changes)
    for alert in alerts:
        push(alert, session)
    run.sources = len(sources)
    run.fetched, run.new_articles = stats["fetched"], stats["new_articles"]
    run.relevant, run.llm_calls = stats["relevant"], stats["llm_calls"]
    run.new_events = sum(1 for c in changes.values() if c == "created")
    run.updated_events = len(changes) - run.new_events
    run.new_relations, run.new_alerts = new_relations, len(alerts)
    run.errors = errors
    failed_sources = {e["source"] for e in errors} & {s.name for s in sources}
    run.status = "ok" if not errors else ("error" if sources and len(failed_sources) >= len(sources)
                                          and not stats["fetched"] else "partial")
    run.finished_at = utcnow()
    session.commit()
