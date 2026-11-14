from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import get_session, utcnow
from ..models import LoginEvent, User
from ..services import auth
from .deps import current_user

router = APIRouter(prefix="/api/auth")
MAX_FAILURES, FAILURE_WINDOW = 10, timedelta(minutes=15)


class LoginIn(BaseModel):
    username: str
    password: str


class PasswordIn(BaseModel):
    old_password: str
    new_password: str


def user_out(user: User) -> dict:
    return {"id": user.id, "username": user.username, "display_name": user.display_name, "role": user.role,
            "role_zh": auth.ROLES.get(user.role, user.role), "is_staff": auth.has_role(user, "operator")}


def _ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "")
    return forwarded.split(",")[0].strip() or (request.client.host if request.client else "")


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, session: Session = Depends(get_session)):
    recent_failures = session.scalar(select(func.count(LoginEvent.id)).where(
        func.lower(LoginEvent.username) == body.username.strip().lower(),
        LoginEvent.success.is_(False), LoginEvent.at >= utcnow() - FAILURE_WINDOW))
    if recent_failures >= MAX_FAILURES:
        raise HTTPException(429, "失败次数过多，请 15 分钟后再试")
    result = auth.login(session, body.username, body.password, _ip(request), request.headers.get("user-agent", ""))
    if result is None:
        raise HTTPException(401, "用户名或密码错误")
    user, token = result
    response.set_cookie(auth.SESSION_COOKIE, token, max_age=auth.SESSION_DAYS * 86400, httponly=True,
                        samesite="lax", secure=get_settings().cookie_secure, path="/")
    return user_out(user)


@router.post("/logout")
def logout(request: Request, response: Response, session: Session = Depends(get_session)):
    auth.logout(session, request.cookies.get(auth.SESSION_COOKIE))
    response.delete_cookie(auth.SESSION_COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user)):
    return user_out(user)


@router.post("/password")
def change_password(body: PasswordIn, request: Request, user: User = Depends(current_user),
                    session: Session = Depends(get_session)):
    if not auth.verify_password(body.old_password, user.password_hash):
        raise HTTPException(400, "原密码不正确")
    try:
        auth.validate_password(body.new_password)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from None
    user.password_hash = auth.hash_password(body.new_password)
    auth.revoke_all(session, user.id, keep_token=request.cookies.get(auth.SESSION_COOKIE))
    session.commit()
    return {"ok": True}
