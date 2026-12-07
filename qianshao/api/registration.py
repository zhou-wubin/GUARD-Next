from datetime import timedelta
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..db import get_session, utcnow
from ..models import RegistrationRequest, User, ClientServiceRequest
from ..services import audit, auth
from .deps import require

router = APIRouter(tags=["注册申请"])
DB = Depends(get_session)
ADMIN = Depends(require("admin"))
MAX_APPLICATIONS_PER_HOUR = 10


class RegistrationIn(BaseModel):
    username: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[a-zA-Z0-9_.-]{3,50}$")]
    display_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    organization: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
    password: Annotated[str, StringConstraints(min_length=auth.MIN_PASSWORD, max_length=128)]


class RegistrationReview(BaseModel):
    action: Literal["approve", "reject"]


@router.post("/api/auth/registration-requests", status_code=202)
def apply(body: RegistrationIn, request: Request, session: Session = DB):
    now = utcnow()
    ip = (request.client.host if request.client else "")[:64]
    recent = session.scalar(select(func.count(RegistrationRequest.id)).where(
        RegistrationRequest.submitted_ip == ip, RegistrationRequest.submitted_at >= now - timedelta(hours=1)))
    if recent >= MAX_APPLICATIONS_PER_HOUR:
        raise HTTPException(429, "近期申请次数过多，请稍后再试")

    username = body.username.lower()
    received = {"status": "received"}
    if auth.find_user(session, username):
        return received
    existing = session.scalar(select(RegistrationRequest).where(RegistrationRequest.username == username))
    if existing and existing.status != "rejected":
        return received

    details = {"display_name": body.display_name, "organization": body.organization,
               "password_hash": auth.hash_password(body.password), "submitted_at": now,
               "submitted_ip": ip, "status": "pending"}
    try:
        if existing is None:
            session.add(RegistrationRequest(username=username, **details))
        else:
            session.execute(update(RegistrationRequest).where(
                RegistrationRequest.id == existing.id, RegistrationRequest.status == "rejected").values(**details))
        session.commit()
    except IntegrityError:
        # A concurrent submission for the same username already recorded the request.
        session.rollback()
    return received


@router.get("/api/admin/registration-requests", dependencies=[ADMIN])
def pending_requests(limit: int = Query(50, ge=1, le=100), session: Session = DB):
    rows = session.scalars(select(RegistrationRequest).where(RegistrationRequest.status == "pending")
                           .order_by(RegistrationRequest.submitted_at, RegistrationRequest.id).limit(limit))
    return [{"id": r.id, "username": r.username, "display_name": r.display_name, "organization": r.organization,
             "submitted_at": r.submitted_at.isoformat()} for r in rows]


@router.post("/api/admin/registration-requests/{request_id}/review")
def review(request_id: int, body: RegistrationReview, session: Session = DB, administrator: User = ADMIN):
    application = session.get(RegistrationRequest, request_id)
    if application is None:
        raise HTTPException(404, "申请不存在")
    if application.status != "pending":
        raise HTTPException(409, "申请已处理，请刷新")

    approved = body.action == "approve"
    if approved and auth.find_user(session, application.username):
        raise HTTPException(409, "该用户名已被使用，可驳回这条申请")
    status = "approved" if approved else "rejected"
    password_hash = application.password_hash
    try:
        result = session.execute(update(RegistrationRequest).where(
            RegistrationRequest.id == request_id, RegistrationRequest.status == "pending"
        ).values(status=status, password_hash=None))
        if result.rowcount != 1:
            raise HTTPException(409, "申请已处理，请刷新")
        if approved:
            customer=User(username=application.username, display_name=application.display_name,
                          password_hash=password_hash, role="client")
            session.add(customer);session.flush()
            session.add(ClientServiceRequest(user_id=customer.id,service="procurement",title="首次使用需求沟通",
                brief=f"账号申请已通过。单位：{application.organization}。请与客户确认关注国家、行业、使用人数和服务期限后再报价。"))
        action = "registration.approved" if approved else "registration.rejected"
        summary = f"{'通过' if approved else '驳回'}注册申请 {application.username}"
        audit.record(session, administrator, action, "registration", request_id, summary)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "该用户名已被使用，可驳回这条申请") from None
    return {"status": status}
