from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from ..db import get_session
from ..models import User
from ..services import auth


def current_user(request: Request, session: Session = Depends(get_session)) -> User:
    user = auth.resolve(session, request.cookies.get(auth.SESSION_COOKIE))
    if user is None:
        raise HTTPException(401, "请先登录")
    return user


def require(role: str):
    """角色由低到高：只读 < 分析师 < 运营 < 管理员。"""

    def dependency(user: User = Depends(current_user)) -> User:
        if not auth.has_role(user, role):
            raise HTTPException(403, f"需要「{auth.ROLES[role]}」及以上权限")
        return user

    return dependency
