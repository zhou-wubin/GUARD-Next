"""早间简报：只呈现变化。历史案例不作为今日新告警。"""

from datetime import timedelta

from sqlalchemy import exists, select
from sqlalchemy.orm import Session, selectinload

from ..db import utcnow
from ..models import Alert, Decision, Project, Relation
from ..rules import freshness


def _item(rel: Relation, since) -> dict:
    ev, p = rel.event, rel.project
    return {
        "relation_id": rel.id,
        "tier": rel.tier,
        "question": (rel.questions or ["需要核实事件与项目的关系"])[0],
        "missing": rel.missing or [],
        "basis": rel.basis or [],
        "relation_evidence": rel.relation_evidence or [],
        "disruption_evidence": rel.disruption_evidence,
        "is_new": rel.updated_at >= since,
        "project": {"id": p.id, "code": p.code, "name": p.name},
        "event": {"id": ev.id, "title": ev.title, "country": ev.country, "event_date": ev.event_date.isoformat(),
                  "severity": ev.severity, "data_status": ev.data_status},
    }


def daily_brief(session: Session) -> dict:
    now = utcnow()
    since = now - timedelta(hours=24)
    week = now - timedelta(days=7)
    rels = session.scalars(
        select(Relation).options(selectinload(Relation.event), selectinload(Relation.project))
        .where(Relation.tier.in_(["pending", "indirect", "direct_verified"]))
        .order_by(Relation.updated_at.desc())
    ).all()
    current = [r for r in rels if r.event.review_status != "rejected" and freshness(r.event) == "current"]

    assessed = exists().where(Decision.project_id == Relation.project_id, Decision.event_id == Relation.event_id)
    candidates = set(session.scalars(select(Relation.id).where(Relation.tier == "pending", ~assessed)))
    pending = [_item(r, since) for r in current if r.id in candidates]
    watch = [_item(r, since) for r in current if r.tier == "indirect" and r.updated_at >= week]
    direct = [_item(r, since) for r in current if r.tier == "direct_verified"]

    # 只有当前事件的关系变化才算「有变化」；历史背景不进入今日视图
    changed_projects = {r.project_id for r in current if r.updated_at >= since}
    projects = session.scalars(select(Project).order_by(Project.code)).all()
    no_change = [{"id": p.id, "code": p.code, "name": p.name} for p in projects if p.id not in changed_projects]

    # 自证 R5：历史事件今天产生的项目告警数，按规则恒为 0。
    history_alerts = 0
    for alert in session.scalars(select(Alert).where(Alert.created_at >= since, Alert.relation_id.is_not(None))):
        rel = session.get(Relation, alert.relation_id)
        if rel is not None and freshness(rel.event) == "history":
            history_alerts += 1
    return {
        "generated_at": now.isoformat(),
        "pending": pending,
        "watch": watch,
        "direct": direct,
        "no_change": no_change,
        "compare": {
            "new_pending": sum(1 for i in pending if i["is_new"]),
            "new_direct": sum(1 for i in direct if i["is_new"]),
            "history_into_today": history_alerts,
        },
        "project_count": len(projects),
    }
