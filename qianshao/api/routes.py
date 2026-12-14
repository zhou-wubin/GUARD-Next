from datetime import timedelta
from typing import Literal
from urllib.parse import parse_qsl

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import Text, cast, func, or_, select
from pydantic import BaseModel, ValidationError
from sqlalchemy.orm import Session, selectinload

from .. import focus
from .. import taxonomy as tx
from ..db import get_session, utcnow
from ..models import Alert, Article, CorrectionSuggestion, Dependency, Event, FetchRun, Follow, Project, Relation, Source, User
from ..pipeline.alerts import alert_for_relation
from ..pipeline.matcher import match_event
from ..rules import AUTO_TIERS, freshness
from ..schemas import EventPatch, FollowIn, ProjectIn, ReasonIn, VerifyIn
from ..services.brief import daily_brief
from ..services import audit, insights, quality
from ..services.verification import UpgradeBlocked, verify
from .deps import current_user, require

router = APIRouter(prefix="/api", dependencies=[Depends(current_user)])
ANALYST = [Depends(require("analyst"))]
DB = Depends(get_session)


# ---------------------------------------------------------------- 序列化
def event_out(ev: Event, full: bool = False) -> dict:
    out = {
        "id": ev.id, "kind": ev.kind, "title": ev.title, "summary": ev.summary, "country": ev.country,
        "countries": ev.countries, "industry": ev.industry, "segment": ev.segment, "subtypes": ev.subtypes,
        "risk_tags": ev.risk_tags, "opportunity_type": ev.opportunity_type, "severity": ev.severity,
        "evidence_level": ev.evidence_level, "event_date": ev.event_date.isoformat(),
        "last_development_at": ev.last_development_at.isoformat(), "source_count": ev.source_count,
        "article_count": ev.article_count, "china_related": ev.china_related, "data_status": ev.data_status,
        "review_status": ev.review_status, "freshness": freshness(ev), "labels_locked": ev.labels_locked,
        "locations": ev.locations, "organizations": ev.organizations, "mechanisms": ev.mechanisms,
        "focus_industry": focus.event_focus_industry(ev),
    }
    if full:
        out |= {
            "attribution_note": ev.attribution_note,
            "evidence_note": ev.evidence_note,
            "first_seen_at": ev.first_seen_at.isoformat(),
            "articles": [
                {"id": a.id, "title": a.title, "url": a.url, "domain": a.domain, "language": a.language,
                 "published_at": a.published_at.isoformat() if a.published_at else None,
                 "source": a.source.name if a.source else a.domain, "labeler": a.labeler,
                 "credibility": a.source.credibility if a.source else ""}
                for a in sorted(ev.articles, key=lambda a: a.published_at or a.fetched_at)
            ],
            "relations": [relation_out(r) for r in ev.relations],
        }
        if ev.kind == "opportunity":
            out["opportunity_detail"] = insights.opportunity_detail(ev)
    return out


def relation_out(rel: Relation) -> dict:
    ev, p = rel.event, rel.project
    return {
        "id": rel.id, "tier": rel.tier, "basis": rel.basis, "questions": rel.questions, "missing": rel.missing,
        "relation_evidence": rel.relation_evidence, "disruption_evidence": rel.disruption_evidence,
        "reviewer": rel.reviewer, "reviewed_at": rel.reviewed_at.isoformat() if rel.reviewed_at else None,
        "note": rel.note, "created_at": rel.created_at.isoformat(), "updated_at": rel.updated_at.isoformat(),
        "project": {"id": p.id, "code": p.code, "name": p.name, "country": p.country},
        "event": {"id": ev.id, "title": ev.title, "summary": ev.summary, "country": ev.country,
                  "event_date": ev.event_date.isoformat(), "severity": ev.severity, "kind": ev.kind,
                  "freshness": freshness(ev), "data_status": ev.data_status, "evidence_level": ev.evidence_level,
                  "source_count": ev.source_count, "review_status": ev.review_status},
    }


def project_out(p: Project) -> dict:
    counts: dict[str, int] = {}
    for r in p.relations:
        if freshness(r.event) == "current":
            counts[r.tier] = counts.get(r.tier, 0) + 1
    return {
        "id": p.id, "code": p.code, "name": p.name, "country": p.country, "industry": p.industry,
        "segment": p.segment, "subtype": p.subtype, "region": p.region, "location": p.location,
        "status": p.status, "owner": p.owner, "followed": p.followed, "note": p.note, "data_status": p.data_status,
        "dependencies": [{"id": d.id, "kind": d.kind, "name": d.name, "aliases": d.aliases,
                          "mechanism": d.mechanism, "note": d.note} for d in p.dependencies],
        "relation_counts": counts,
    }


def alert_out(a: Alert) -> dict:
    return {"id": a.id, "kind": a.kind, "title": a.title, "body": a.body, "project_id": a.project_id,
            "event_id": a.event_id, "relation_id": a.relation_id, "created_at": a.created_at.isoformat(),
            "read": a.read_at is not None, "pushed": a.pushed_at is not None}


def run_out(r: FetchRun) -> dict:
    return {c: getattr(r, c) for c in (
        "id", "trigger", "status", "sources", "fetched", "new_articles", "relevant", "new_events",
        "updated_events", "new_relations", "new_alerts", "llm_calls", "errors",
    )} | {"started_at": r.started_at.isoformat(), "finished_at": r.finished_at.isoformat() if r.finished_at else None}


def _get(session: Session, model, obj_id: int):
    obj = session.get(model, obj_id)
    if obj is None:
        raise HTTPException(404, "不存在")
    return obj


# ---------------------------------------------------------------- 元数据与统计
@router.get("/meta")
def meta():
    return tx.meta() | {"focus": focus.meta()}


@router.get("/stats")
def stats(session: Session = DB):
    rels = session.scalars(select(Relation).options(selectinload(Relation.event))).all()
    current = [r for r in rels if r.event.review_status != "rejected" and freshness(r.event) == "current"]
    projects = session.scalars(select(Project)).all()
    last_run = session.scalars(select(FetchRun).order_by(FetchRun.id.desc()).limit(1)).first()
    return {
        "projects": len(projects),
        "countries": sorted({p.country for p in projects}),
        "strong": sum(1 for r in current if r.tier == "direct_verified"),
        "pending": sum(1 for r in current if r.tier == "pending"),
        "indirect": sum(1 for r in current if r.tier == "indirect"),
        "events": session.scalar(select(func.count(Event.id))),
        "events_7d": session.scalar(select(func.count(Event.id)).where(Event.first_seen_at >= utcnow() - timedelta(days=7))),
        "articles": session.scalar(select(func.count(Article.id))),
        "unread": session.scalar(select(func.count(Alert.id)).where(Alert.read_at.is_(None))),
        "last_run": run_out(last_run) if last_run else None,
    }


@router.get("/brief/daily")
def brief(session: Session = DB):
    return daily_brief(session)


@router.get("/news/latest")
def latest_news(country: str | None = None, limit: int = Query(6, ge=1, le=30), session: Session = DB):
    if country is not None and country not in focus.FOCUS_COUNTRIES:
        raise HTTPException(422, "请选择重点国")
    country_labels = cast(Article.labels["countries"], Text)
    countries = (country,) if country else focus.FOCUS_COUNTRIES
    query = select(Article).join(Source).where(
        Source.kind == "newsdata", or_(*(country_labels.like(f'%"{code}"%') for code in countries))
    )
    articles = session.scalars(query.order_by(func.coalesce(Article.published_at, Article.fetched_at).desc(),
                                              Article.id.desc()).limit(limit)).all()
    sources = session.scalars(select(Source).where(Source.kind == "newsdata", Source.last_status == "ok")).all()
    if country:
        code = focus.NEWS_COUNTRY_CODES[country]
        sources = [source for source in sources
                   if code in dict(parse_qsl(source.query)).get("country", "").lower().split(",")]
    checked = max((source.last_fetched_at for source in sources if source.last_fetched_at), default=None)
    return {
        "last_checked_at": checked.isoformat() if checked else None,
        "items": [
            {"title": article.title, "url": article.url, "domain": article.domain, "event_id": article.event_id,
             "published_at": article.published_at.isoformat() if article.published_at else None}
            for article in articles
        ],
    }


# ---------------------------------------------------------------- 事件
@router.get("/events")
def list_events(
    session: Session = DB,
    country: str | None = None, industry: str | None = None, tag: str | None = None,
    kind: str | None = None, freshness_filter: str | None = Query(None, alias="freshness"),
    review: str | None = None, data_status: str | None = None, q: str | None = None,
    limit: int = Query(50, le=200), offset: int = 0,
):
    query = select(Event).order_by(Event.event_date.desc(), Event.id.desc())
    if industry:
        query = query.where(Event.industry == industry)
    if kind:
        query = query.where(Event.kind == kind)
    if review:
        query = query.where(Event.review_status == review)
    if data_status:
        query = query.where(Event.data_status == data_status)
    if q:
        query = query.where(or_(Event.title.ilike(f"%{q}%"), Event.summary.ilike(f"%{q}%")))
    # 国家、标签存在 JSON 数组里，跨数据库最稳的做法是在 Python 侧过滤
    events = [
        e for e in session.scalars(query).all()
        if (not country or country in (e.countries or [e.country]))
        and (not tag or tag in (e.risk_tags or []))
        and (not freshness_filter or freshness(e) == freshness_filter)
    ]
    return {"total": len(events), "items": [event_out(e) for e in events[offset:offset + limit]]}


@router.get("/events/{event_id}")
def get_event(event_id: int, session: Session = DB):
    ev = _get(session, Event, event_id)
    suggestions = session.scalars(select(CorrectionSuggestion).where(CorrectionSuggestion.event_id == ev.id)
                                  .order_by(CorrectionSuggestion.id.desc()).limit(10)).all()
    return event_out(ev, full=True) | {"suggestions": [
        {"id": x.id, "username": x.username, "status": x.status, "reason": x.reason, "created_at": x.created_at.isoformat(),
         "review_note": x.review_note} for x in suggestions]}


@router.patch("/events/{event_id}")
def patch_event(event_id: int, body: EventPatch, session: Session = DB, user: User = Depends(require("operator"))):
    ev = _get(session, Event, event_id)
    changes = body.model_dump(exclude_unset=True)
    before = quality.event_snapshot(ev, changes)
    alerts = quality.apply_event_changes(session, ev, changes)
    after = quality.event_snapshot(ev, changes)
    changed = [k for k in changes if not quality.same_value(before[k], after[k])]
    audit.record(session, user, "event.update", "event", ev.id,
                 f"修正「{ev.title}」的标签：{'、'.join(changed) or '无变化'}", before, after)
    session.commit()
    return event_out(ev, full=True) | {"new_alerts": alerts}


class SuggestionIn(BaseModel):
    changes: dict
    reason: str = ""


@router.post("/events/{event_id}/suggestions", status_code=201)
def suggest_correction(event_id: int, body: SuggestionIn, session: Session = DB, user: User = Depends(require("analyst"))):
    """分析师发现标签有误时提交建议，运营在管理台「数据质量」里审核。"""
    ev = _get(session, Event, event_id)
    try:
        sug = quality.create_suggestion(session, ev, user, body.changes, body.reason)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    except ValidationError as exc:
        raise HTTPException(400, "建议的内容格式不对：" + "；".join(e["msg"] for e in exc.errors())) from None
    audit.record(session, user, "suggestion.create", "event", ev.id, f"对「{ev.title}」提交纠错建议：{sug.reason}",
                 None, sug.changes)
    session.commit()
    return {"id": sug.id, "status": sug.status}


# ---------------------------------------------------------------- 项目
def _apply_project(p: Project, body: ProjectIn) -> None:
    for key, value in body.model_dump(exclude={"dependencies"}).items():
        setattr(p, key, value)
    p.dependencies = [Dependency(**d.model_dump()) for d in body.dependencies]


def _rematch_project(session: Session, project: Project) -> None:
    """台账变化后，对当前事件重新匹配这个项目。"""
    session.flush()
    for ev in session.scalars(select(Event)).all():
        if freshness(ev) != "current":
            continue
        for rel, _ in match_event(session, ev):
            if rel.project_id == project.id:
                alert_for_relation(session, rel)


@router.get("/projects")
def list_projects(session: Session = DB):
    projects = session.scalars(select(Project).options(selectinload(Project.relations)).order_by(Project.code)).all()
    return [project_out(p) for p in projects]


@router.get("/projects/{project_id}")
def get_project(project_id: int, session: Session = DB):
    p = _get(session, Project, project_id)
    rels = sorted(p.relations, key=lambda r: r.event.event_date, reverse=True)
    return project_out(p) | {"relations": [relation_out(r) for r in rels]}


@router.post("/projects", status_code=201)
def create_project(body: ProjectIn, session: Session = DB, user: User = Depends(require("analyst"))):
    if session.scalar(select(Project.id).where(Project.code == body.code)):
        raise HTTPException(409, f"项目编号 {body.code} 已存在")
    p = Project()
    _apply_project(p, body)
    session.add(p)
    _rematch_project(session, p)
    audit.record(session, user, "project.create", "project", p.id, f"新增项目 {p.code} {p.name}", None,
                 body.model_dump(mode="json"))
    session.commit()
    return project_out(p)


@router.put("/projects/{project_id}")
def update_project(project_id: int, body: ProjectIn, session: Session = DB, user: User = Depends(require("analyst"))):
    p = _get(session, Project, project_id)
    before = project_out(p)
    before = {k: before[k] for k in body.model_dump() if k in before}
    _apply_project(p, body)
    audit.record(session, user, "project.update", "project", p.id, f"修改项目 {p.code} {p.name}", before,
                 body.model_dump(mode="json"))
    _rematch_project(session, p)
    session.commit()
    return project_out(p)


@router.delete("/projects/{project_id}", status_code=204)
def delete_project(project_id: int, session: Session = DB, user: User = Depends(require("analyst"))):
    p = _get(session, Project, project_id)
    audit.record(session, user, "project.delete", "project", p.id, f"删除项目 {p.code} {p.name}",
                 {k: v for k, v in project_out(p).items() if k != "relation_counts"}, None)
    session.delete(p)
    session.commit()


# ---------------------------------------------------------------- 关系与核验
@router.get("/relations")
def list_relations(session: Session = DB, tier: str | None = None, project_id: int | None = None,
                   freshness_filter: str | None = Query(None, alias="freshness")):
    query = select(Relation).options(selectinload(Relation.event), selectinload(Relation.project))
    if tier:
        query = query.where(Relation.tier.in_(tier.split(",")))
    if project_id:
        query = query.where(Relation.project_id == project_id)
    rels = session.scalars(query.order_by(Relation.updated_at.desc())).all()
    return [relation_out(r) for r in rels if not freshness_filter or freshness(r.event) == freshness_filter]


def _reviewer(body_reviewer: str, user: User) -> str:
    """核验人默认记当前登录账号，避免手填。"""
    return body_reviewer.strip() or user.display_name or user.username


@router.post("/relations/{relation_id}/verify")
def verify_relation(relation_id: int, body: VerifyIn, session: Session = DB, user: User = Depends(require("analyst"))):
    rel = _get(session, Relation, relation_id)
    evidence = [e.model_dump() for e in body.relation_evidence]
    disruption = body.disruption_evidence.model_dump() if body.disruption_evidence else None
    try:
        alert = verify(session, rel, evidence, disruption, _reviewer(body.reviewer, user), body.note)
    except UpgradeBlocked as exc:
        raise HTTPException(422, {"message": "不满足强提醒门槛，不能升级为已核实直接影响", "missing": exc.missing})
    audit.record(session, user, "relation.verify", "relation", rel.id,
                 f"{rel.project.code} ← 「{rel.event.title}」核验为已核实直接影响", None,
                 {"relation_evidence": evidence, "disruption_evidence": disruption, "note": body.note})
    session.commit()
    return relation_out(rel) | {"alert_created": alert is not None}


@router.post("/relations/{relation_id}/downgrade")
def downgrade_relation(relation_id: int, body: ReasonIn, session: Session = DB, user: User = Depends(require("analyst"))):
    rel = _get(session, Relation, relation_id)
    if rel.tier not in AUTO_TIERS | {"direct_verified"}:
        raise HTTPException(409, "当前档位不能降级")
    before = rel.tier
    rel.tier, rel.note, rel.reviewer = "indirect", body.reason, _reviewer(body.reviewer, user)
    rel.reviewed_at = rel.updated_at = utcnow()
    audit.record(session, user, "relation.downgrade", "relation", rel.id,
                 f"{rel.project.code} ← 「{rel.event.title}」降为间接关联：{body.reason}", {"tier": before}, {"tier": rel.tier})
    session.commit()
    return relation_out(rel)


@router.post("/relations/{relation_id}/reject")
def reject_relation(relation_id: int, body: ReasonIn, session: Session = DB, user: User = Depends(require("analyst"))):
    rel = _get(session, Relation, relation_id)
    before = rel.tier
    rel.tier, rel.note, rel.reviewer = "rejected", body.reason, _reviewer(body.reviewer, user)
    rel.reviewed_at = rel.updated_at = utcnow()
    audit.record(session, user, "relation.reject", "relation", rel.id,
                 f"{rel.project.code} ← 「{rel.event.title}」驳回：{body.reason}", {"tier": before}, {"tier": rel.tier})
    session.commit()
    return relation_out(rel)


# ---------------------------------------------------------------- 消息
@router.get("/alerts")
def list_alerts(session: Session = DB, kind: str | None = None, unread: bool = False, limit: int = Query(100, le=500)):
    query = select(Alert).order_by(Alert.created_at.desc(), Alert.id.desc())
    if kind:
        query = query.where(Alert.kind == kind)
    if unread:
        query = query.where(Alert.read_at.is_(None))
    return [alert_out(a) for a in session.scalars(query.limit(limit)).all()]


@router.post("/alerts/read-all")
def read_all(session: Session = DB):
    now = utcnow()
    for a in session.scalars(select(Alert).where(Alert.read_at.is_(None))).all():
        a.read_at = now
    session.commit()
    return {"ok": True}


@router.post("/alerts/{alert_id}/read")
def read_alert(alert_id: int, session: Session = DB):
    a = _get(session, Alert, alert_id)
    a.read_at = a.read_at or utcnow()
    session.commit()
    return alert_out(a)


# ---------------------------------------------------------------- 关注
@router.get("/follows")
def list_follows(session: Session = DB):
    return [{"id": f.id, "target_type": f.target_type, "target_value": f.target_value, "pref": f.pref}
            for f in session.scalars(select(Follow).order_by(Follow.target_type, Follow.id)).all()]


@router.post("/follows", status_code=201, dependencies=ANALYST)
def upsert_follow(body: FollowIn, session: Session = DB):
    f = session.scalar(select(Follow).where(Follow.target_type == body.target_type,
                                            Follow.target_value == body.target_value))
    if f is None:
        f = Follow(target_type=body.target_type, target_value=body.target_value)
        session.add(f)
    f.pref = body.pref
    session.commit()
    return {"id": f.id, "target_type": f.target_type, "target_value": f.target_value, "pref": f.pref}


@router.delete("/follows/{follow_id}", status_code=204, dependencies=ANALYST)
def delete_follow(follow_id: int, session: Session = DB):
    session.delete(_get(session, Follow, follow_id))
    session.commit()


# ---------------------------------------------------------------- Guard Atlas 国别洞察 / Guard Radar 机会雷达
@router.get("/atlas")
def atlas(days: int = 30, scope: str = "all", session: Session = DB):
    return insights.country_overview(session, days, scope)


@router.get("/atlas/{iso}")
def atlas_country(iso: str, days: int = 30, session: Session = DB):
    try:
        data = insights.country_detail(session, iso.upper(), days)
    except KeyError:
        raise HTTPException(404, "不在覆盖范围内的国家")
    data["risks"] = [event_out(e) for e in data["risks"]]
    data["china_events"] = [event_out(e) for e in data["china_events"]]
    data["opportunities"] = [event_out(e) | {"detail": insights.opportunity_detail(e)} for e in data["opportunities"]]
    return data


@router.get("/radar")
def radar(days: int = 90, country: str | None = None, industry: str | None = None,
          type: str | None = None, stage: str | None = None, mine: bool = False, scope: str = "all",
          view: Literal["all", "procurement", "deadlines"] = "all",
          q: str | None = Query(None, max_length=200),
          session: Session = DB):
    data = insights.opportunity_radar(session, days, country=country, industry=industry, otype=type, mine=mine,
                                      stage=stage, scope=scope, view=view, q=q)
    data["items"] = [event_out(ev) | {"match": m, "detail": d} for ev, m, d in data["items"]]
    return data
