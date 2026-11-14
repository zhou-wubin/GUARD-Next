"""Versioned assessments. Evaluation has no publication or delivery side effects."""

import hashlib
import json
from uuid import uuid4

from sqlalchemy import select, update

from ..db import utcnow
from ..models import Decision, DecisionRevision, Event, Project
from ..pipeline.matcher import evaluate, event_text
from ..rules import freshness
from .settings import get_all

POLICY_VERSION = "project-impact.v1"


class Conflict(ValueError):
    pass


def _hash(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def policy(session):
    cfg = get_all(session)
    return {"version": POLICY_VERSION, "freshness_days": cfg["freshness_days"],
            "cross_border": sorted(cfg["cross_border_mechanisms"])}


def inputs(event, project, rules):
    sources = [{"title": a.title, "url": a.url, "domain": a.domain} for a in sorted(event.articles, key=lambda a: a.id)]
    blob = event_text(event)
    deps = [{"kind": d.kind, "name": d.name, "aliases": d.aliases, "mechanism": d.mechanism}
            for d in project.dependencies]
    project_data = {"id": project.id, "name": project.name, "code": project.code, "country": project.country,
                    "industry": project.industry, "status": project.status, "location": project.location,
                    "data_status": project.data_status, "dependencies": deps}
    event_data = {"id": event.id, "title": event.title, "country": event.country, "countries": event.countries,
                  "industry": event.industry, "kind": event.kind, "mechanisms": event.mechanisms,
                  "review_status": event.review_status, "event_date": event.event_date.isoformat(),
                  "last_development_at": event.last_development_at.isoformat(), "data_status": event.data_status}
    fingerprints = {"project": _hash(project_data), "event": _hash([event_data, blob, sources]), "policy": _hash(rules)}
    return blob, sources, fingerprints


def assess(event, project, rules, at):
    blob, sources, fingerprints = inputs(event, project, rules)
    is_current = freshness(event, on=at.date(), days=rules["freshness_days"]) == "current"
    historical = not is_current
    if event.review_status == "rejected" or event.kind != "risk":
        raise Conflict("只可对未被否定的风险事件发起项目风险研判")
    result = evaluate(event, project, blob, cross_border=rules["cross_border"])
    gaps = []
    if not project.dependencies:
        gaps.append("项目尚未登记作业地点、运输路线、服务商或合同等依赖")
    if not sources:
        gaps.append("事件没有可追溯报道，先核实原始出处")
    if historical:
        gaps.append("历史事件，仅供回顾")
    if project.status == "prospect":
        gaps.append("拟投项目：先核实计划中的依赖与准入条件，不能确认已发生业务受扰")
    return {"project": {"id": project.id, "code": project.code, "name": project.name},
            "event": {"id": event.id, "title": event.title, "event_date": event.event_date.isoformat()},
            "match": result or {"tier": "unmatched", "basis": [], "questions": ["根据现有资料未发现直接关联；请结合资料缺口判断。"], "missing": []},
            "gaps": gaps, "sources": sources, "historical": historical,
            "sample": event.data_status != "live" or project.data_status != "live",
            "prospect": project.status == "prospect", "assessed_at": at.isoformat() + "Z",
            "inputs": fingerprints, "policy": rules, "review": None, "publication": "draft"}


def last_revision(session, decision):
    return session.get(DecisionRevision, (decision.id, decision.revision))


def needs_review(session, decision, snapshot, rules):
    project = session.get(Project, decision.project_id) if decision.project_id is not None else None
    event = session.get(Event, decision.event_id) if decision.event_id is not None else None
    if event is None or project is None:
        return True
    if snapshot["historical"] != (freshness(event, days=rules["freshness_days"]) == "history"):
        return True
    return inputs(event, project, rules)[2] != snapshot["inputs"]


def append_revision(session, decision, snapshot, actor, action, *, expected):
    now = utcnow()
    if expected == 0:
        decision.revision, decision.updated_at = 1, now
        session.add(decision)
    else:
        changed = session.execute(update(Decision).where(Decision.id == decision.id, Decision.revision == expected)
                                  .values(revision=expected + 1, updated_at=now))
        if changed.rowcount != 1:
            raise Conflict("研判已被更新，请刷新后再操作")
    revision = DecisionRevision(decision_id=decision.id, number=expected + 1, snapshot=snapshot,
                                actor=actor, action=action, created_at=now)
    session.add(revision)
    session.flush()
    return revision


def create_or_refresh(session, project, event, actor):
    snapshot = assess(event, project, policy(session), utcnow())
    decision = session.scalar(select(Decision).where(Decision.event_id == event.id, Decision.project_id == project.id))
    if decision is None:
        decision = Decision(id=uuid4().hex, event_id=event.id, project_id=project.id)
        return decision, append_revision(session, decision, snapshot, actor, "assessed", expected=0)
    previous = last_revision(session, decision)
    if previous.snapshot["publication"] == "published":
        # Opening the same project/event from a different entry point opens the existing conclusion.
        return decision, previous
    if previous.snapshot["publication"] == "draft" and previous.snapshot["inputs"] == snapshot["inputs"] and previous.snapshot["historical"] == snapshot["historical"]:
        return decision, previous
    # After a withdrawal, the new draft is visible only to staff. External readers still see the withdrawal.
    return decision, append_revision(session, decision, snapshot, actor, "reassessed", expected=previous.number)


def view(decision, revision, *, stale=False):
    snapshot = revision.snapshot
    return {"decision_id": decision.id, "revision": revision.number, "updated_at": revision.created_at.isoformat() + "Z",
            "status": "needs_review" if stale and snapshot["publication"] != "withdrawn" else snapshot["publication"],
            **snapshot}
