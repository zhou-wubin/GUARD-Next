import hashlib
import secrets
from datetime import timedelta
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import exists, func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from ..db import get_session, utcnow
from ..models import Decision, DecisionAccessKey, DecisionRevision, Event, Project, Relation, User
from ..rules import RELATION_EVIDENCE_KINDS, freshness, today
from ..services import audit, auth, decisions as svc
from .deps import current_user, require

router = APIRouter(prefix="/api/v1", tags=["研判引擎"])
DB = Depends(get_session)
ANALYST = Depends(require("analyst"))
ADMIN = Depends(require("admin"))
Note = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2500)]
Published = DecisionRevision.action.in_(["published", "withdrawn"])


class AssessIn(BaseModel):
    project_id: int = Field(gt=0)
    event_id: int = Field(gt=0)


class ChangeIn(BaseModel):
    revision: int = Field(gt=0)


class Evidence(BaseModel):
    detail: Note
    reference: Note  # URL or an auditable internal record identifier


class RelationEvidence(Evidence):
    kind: Literal["location", "route", "provider", "contract", "proximity"]


class ReviewIn(ChangeIn):
    outcome: Literal["confirmed", "rejected"]
    note: Note
    relationship: list[RelationEvidence] = Field(default_factory=list, max_length=10)
    disruption: Evidence | None = None


class WithdrawIn(ChangeIn):
    reason: Note


class KeyIn(BaseModel):
    project_id: int = Field(gt=0)
    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    expires_days: int = Field(default=30, ge=1, le=180)


def _get(session, model, id_):
    result = session.get(model, id_)
    if result is None:
        raise HTTPException(404, "记录不存在")
    return result


def _latest_public(session, decision_id):
    return session.scalar(select(DecisionRevision).where(DecisionRevision.decision_id == decision_id, Published)
                          .order_by(DecisionRevision.number.desc()).limit(1))


def _output(session, decision, revision, rules=None):
    rules = rules or svc.policy(session)
    return svc.view(decision, revision, stale=svc.needs_review(session, decision, revision.snapshot, rules))


def _commit(session, fn):
    try:
        decision, revision = fn()
        session.commit()
    except (svc.Conflict, IntegrityError) as exc:
        session.rollback()
        raise HTTPException(409, str(exc) if isinstance(exc, svc.Conflict) else "记录刚被更新，请刷新") from None
    except OperationalError as exc:
        if "locked" not in str(exc.orig).lower():
            raise
        session.rollback()
        raise HTTPException(409, "记录正在更新，请稍后刷新") from None
    return _output(session, decision, revision)


@router.post("/assessments")
def assess(body: AssessIn, response: Response, session: Session = DB, user: User = ANALYST):
    project, event = _get(session, Project, body.project_id), _get(session, Event, body.event_id)
    result = _commit(session, lambda: svc.create_or_refresh(session, project, event, user.username))
    response.headers["Location"] = f"/api/v1/decisions/{result['decision_id']}"
    return result


@router.get("/decisions")
def list_decisions(project_id: int | None = None, publication: Literal["draft", "published", "withdrawn"] | None = None,
                   limit: int = Query(30, ge=1, le=100), session: Session = DB, user: User = Depends(current_user)):
    staff = auth.has_role(user, "analyst")
    if staff and not publication:
        numbers = select(Decision.id.label("decision_id"), Decision.revision.label("number")).subquery()
    else:
        q = select(DecisionRevision.decision_id, func.max(DecisionRevision.number).label("number"))
        if publication in {"published", "withdrawn"} or not staff:
            q = q.where(Published)
        numbers = q.group_by(DecisionRevision.decision_id).subquery()
    query = select(Decision, DecisionRevision).join(numbers, Decision.id == numbers.c.decision_id).join(
        DecisionRevision, (DecisionRevision.decision_id == Decision.id) & (DecisionRevision.number == numbers.c.number))
    if project_id is not None:
        query = query.where(Decision.project_id == project_id)
    if publication is not None:
        query = query.where(DecisionRevision.snapshot["publication"].as_string() == publication)
    rules = svc.policy(session)
    return [_output(session, d, r, rules) for d, r in session.execute(
        query.order_by(DecisionRevision.created_at.desc(), Decision.id).limit(limit))]


@router.get("/assessment-candidates")
def list_candidates(limit: int = Query(30, ge=1, le=100), session: Session = DB, user: User = ANALYST):
    """Recent, eligible pipeline signals that have not already become a decision."""
    cutoff = today() - timedelta(days=svc.policy(session)["freshness_days"])
    already_assessed = exists().where(Decision.project_id == Relation.project_id, Decision.event_id == Relation.event_id)
    rows = session.execute(select(Project, Event).select_from(Relation).join(Relation.project).join(Relation.event)
                           .where(Relation.tier == "pending", Event.kind == "risk", Event.review_status != "rejected",
                                  (Event.last_development_at >= cutoff) | (Event.event_date >= cutoff), ~already_assessed)
                           .order_by(Relation.updated_at.desc(), Relation.id.desc()).limit(limit))
    return [{"project": {"id": p.id, "code": p.code, "name": p.name},
             "event": {"id": e.id, "title": e.title}} for p, e in rows]


def _principal(request, session):
    header = request.headers.get("authorization")
    if header is not None:
        scheme, _, token = header.partition(" ")
        if scheme.lower() == "bearer" and 0 < len(token) <= 128:
            key = session.scalar(select(DecisionAccessKey).where(
                DecisionAccessKey.digest == hashlib.sha256(token.encode()).hexdigest(),
                DecisionAccessKey.revoked_at.is_(None), DecisionAccessKey.expires_at > utcnow()))
            if key is not None:
                return None, key
        raise HTTPException(401, "应用凭证无效或已过期", headers={"WWW-Authenticate": "Bearer"})
    return current_user(request, session), None


@router.get("/decisions/{decision_id}")
def get_decision(decision_id: str, request: Request, session: Session = DB):
    user, key = _principal(request, session)
    decision = _get(session, Decision, decision_id)
    if key is not None and decision.project_id != key.project_id:
        raise HTTPException(404, "记录不存在")
    revision = svc.last_revision(session, decision) if user and auth.has_role(user, "analyst") else _latest_public(session, decision_id)
    if revision is None or (key is not None and revision.snapshot["sample"]):
        raise HTTPException(404, "没有可读取的已发布结果")
    return _output(session, decision, revision)


@router.get("/decisions/{decision_id}/history")
def history(decision_id: str, limit: int = Query(20, ge=1, le=100), session: Session = DB, user: User = ANALYST):
    decision = _get(session, Decision, decision_id)
    rows = session.scalars(select(DecisionRevision).where(DecisionRevision.decision_id == decision.id)
                           .order_by(DecisionRevision.number.desc()).limit(limit))
    return [svc.view(decision, row) | {"actor": row.actor, "action": row.action} for row in rows]


def _draft(session, decision, expected):
    revision = svc.last_revision(session, decision)
    if revision.number != expected or revision.snapshot["publication"] != "draft":
        raise svc.Conflict("只能操作当前草稿，请刷新")
    if svc.needs_review(session, decision, revision.snapshot, svc.policy(session)):
        raise svc.Conflict("项目、事件或规则已变更，请先重新评估")
    return revision.snapshot


def _confirmation_allowed(session, decision, snapshot):
    event = session.get(Event, decision.event_id)
    if snapshot["prospect"] or freshness(event, days=snapshot["policy"]["freshness_days"]) == "history":
        raise HTTPException(422, "拟投项目或历史事件只支持记录核查，不可确认为当前直接影响")


@router.post("/decisions/{decision_id}/review")
def review(decision_id: str, body: ReviewIn, session: Session = DB, user: User = ANALYST):
    decision = _get(session, Decision, decision_id)

    def change():
        snapshot = _draft(session, decision, body.revision)
        if body.outcome == "confirmed":
            _confirmation_allowed(session, decision, snapshot)
            if not body.disruption or not any(e.kind in RELATION_EVIDENCE_KINDS for e in body.relationship):
                raise HTTPException(422, "确认直接影响需填写具体关系与业务受扰两类证据，并附出处或记录编号")
        review_data = body.model_dump(exclude={"revision"}) | {"by": user.username, "at": utcnow().isoformat() + "Z"}
        return decision, svc.append_revision(session, decision, snapshot | {"review": review_data}, user.username,
                                             "reviewed", expected=body.revision)

    return _commit(session, change)


@router.post("/decisions/{decision_id}/publish")
def publish(decision_id: str, body: ChangeIn, session: Session = DB, user: User = ANALYST):
    decision = _get(session, Decision, decision_id)

    def change():
        snapshot = _draft(session, decision, body.revision)
        if not snapshot["review"]:
            raise svc.Conflict("请先核验再发布")
        if snapshot["review"]["outcome"] == "confirmed":
            _confirmation_allowed(session, decision, snapshot)
        return decision, svc.append_revision(session, decision, snapshot | {"publication": "published"},
                                             user.username, "published", expected=body.revision)

    return _commit(session, change)


@router.post("/decisions/{decision_id}/withdraw")
def withdraw(decision_id: str, body: WithdrawIn, session: Session = DB, user: User = ANALYST):
    decision = _get(session, Decision, decision_id)

    def change():
        revision = svc.last_revision(session, decision)
        if revision.number != body.revision or revision.snapshot["publication"] != "published":
            raise svc.Conflict("只能撤回当前发布版本，请刷新")
        snapshot = revision.snapshot | {"publication": "withdrawn", "withdrawal_reason": body.reason}
        return decision, svc.append_revision(session, decision, snapshot, user.username, "withdrawn", expected=body.revision)

    return _commit(session, change)


@router.post("/integration/keys", status_code=201)
def create_key(body: KeyIn, response: Response, session: Session = DB, user: User = ADMIN):
    project = _get(session, Project, body.project_id)
    if project.data_status != "live":
        raise HTTPException(422, "样例项目不开放外部调用")
    token = "guard_" + secrets.token_urlsafe(32)
    key = DecisionAccessKey(id=uuid4().hex, digest=hashlib.sha256(token.encode()).hexdigest(), project_id=project.id,
                            label=body.label, expires_at=utcnow() + timedelta(days=body.expires_days))
    session.add(key)
    audit.record(session, user, "integration.key.created", "decision_key", key.id, f"创建项目 {project.code} 的查询凭证")
    session.commit()
    response.headers["Cache-Control"] = "no-store"
    return {"key_id": key.id, "token": token, "project_id": key.project_id, "expires_at": key.expires_at.isoformat() + "Z"}


@router.get("/integration/keys")
def list_keys(limit: int = Query(50, ge=1, le=100), session: Session = DB, user: User = ADMIN):
    rows = session.execute(select(DecisionAccessKey, Project).join(Project, Project.id == DecisionAccessKey.project_id)
                           .order_by(DecisionAccessKey.expires_at.desc(), DecisionAccessKey.id).limit(limit))
    now = utcnow()
    return [{"key_id": k.id, "label": k.label, "project_id": p.id, "project_code": p.code,
             "expires_at": k.expires_at.isoformat() + "Z",
             "status": "revoked" if k.revoked_at else "expired" if k.expires_at <= now else "active"} for k, p in rows]


@router.delete("/integration/keys/{key_id}", status_code=204)
def revoke_key(key_id: str, session: Session = DB, user: User = ADMIN):
    key = _get(session, DecisionAccessKey, key_id)
    if key.revoked_at is None:
        key.revoked_at = utcnow()
        audit.record(session, user, "integration.key.revoked", "decision_key", key.id, f"撤销项目 #{key.project_id} 的查询凭证")
        session.commit()
