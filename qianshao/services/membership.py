from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from ..db import get_session, utcnow
from ..models import Membership, User
from . import auth


def access(session: Session, user: User | None) -> dict:
    if not user or not user.active:
        return {"active": False, "staff": False, "expires_at": None}
    # 旧角色用于团队内部协作，不对外售卖；新注册客户使用独立 client 角色。
    staff = user.role in ("admin", "operator", "analyst", "viewer")
    row = session.get(Membership, user.id)
    enabled = bool(row and row.enabled and row.expires_at and row.expires_at > utcnow())
    return {"active": staff or enabled, "staff": staff,
            "expires_at": row.expires_at.isoformat()+"Z" if row and row.expires_at else None}


def require_member(request, session):
    user = auth.resolve(session, request.cookies.get(auth.SESSION_COOKIE))
    if user is None:
        raise HTTPException(401, "请登录客户账号")
    if not access(session, user)["active"]:
        raise HTTPException(403, "会员未开通或已到期，请联系运营人员开通")
    return user
