"""账号与会话。密码用标准库 scrypt 加盐哈希；会话存服务端，Cookie 里只有随机令牌。"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..config import get_settings
from ..db import utcnow
from ..models import AuthSession, LoginEvent, User

ROLES = {"client": "客户账号", "admin": "管理员", "operator": "运营", "analyst": "分析师", "viewer": "只读"}
ROLE_RANK = {"client": 0, "viewer": 1, "analyst": 2, "operator": 3, "admin": 4}
SESSION_COOKIE = "guard_next_session"
SESSION_DAYS = 14
MIN_PASSWORD = 8
_SCRYPT = {"n": 2**14, "r": 8, "p": 1}


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, dklen=32, **_SCRYPT)
    return f"scrypt${_SCRYPT['n']}${_SCRYPT['r']}${_SCRYPT['p']}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        _, n, r, p, salt, digest = stored.split("$")
        candidate = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), dklen=32, n=int(n), r=int(r), p=int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(candidate.hex(), digest)


def has_role(user: User, minimum: str) -> bool:
    return ROLE_RANK.get(user.role, 0) >= ROLE_RANK[minimum]


def validate_password(password: str) -> None:
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"密码至少 {MIN_PASSWORD} 位")


def find_user(session: Session, username: str) -> User | None:
    return session.scalar(select(User).where(func.lower(User.username) == username.strip().lower()))


def create_user(session: Session, username: str, password: str, role: str = "viewer", display_name: str = "") -> User:
    username = username.strip()
    if not username:
        raise ValueError("用户名不能为空")
    if role not in ROLES:
        raise ValueError(f"未知角色：{role}")
    validate_password(password)
    if find_user(session, username):
        raise ValueError(f"用户名 {username} 已存在")
    user = User(username=username, display_name=display_name or username, role=role,
                password_hash=hash_password(password))
    session.add(user)
    session.flush()
    return user


def bootstrap_admin(session: Session) -> User | None:
    """库里还没有任何账号、且 .env 配了 QS_ADMIN_PASSWORD 时，创建第一个管理员。"""
    s = get_settings()
    if not s.admin_password or session.scalar(select(func.count(User.id))):
        return None
    user = create_user(session, s.admin_user or "admin", s.admin_password, role="admin", display_name="管理员")
    session.commit()
    return user


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def login(session: Session, username: str, password: str, ip: str = "", user_agent: str = "") -> tuple[User, str] | None:
    user = find_user(session, username)
    ok = user is not None and user.active and verify_password(password, user.password_hash)
    session.add(LoginEvent(username=username.strip()[:50], user_id=user.id if user else None, success=ok, ip=ip[:64]))
    if not ok:
        session.commit()
        return None
    token = secrets.token_urlsafe(32)
    now = utcnow()
    session.add(AuthSession(token_hash=_token_hash(token), user_id=user.id, expires_at=now + timedelta(days=SESSION_DAYS),
                            ip=ip[:64], user_agent=user_agent[:300]))
    user.last_login_at = now
    session.commit()
    return user, token


def resolve(session: Session, token: str | None) -> User | None:
    if not token:
        return None
    auth = session.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
    if auth is None or auth.expires_at < utcnow() or not auth.user.active:
        return None
    return auth.user


def logout(session: Session, token: str | None) -> None:
    if token:
        auth = session.scalar(select(AuthSession).where(AuthSession.token_hash == _token_hash(token)))
        if auth is not None:
            session.delete(auth)
            session.commit()


def revoke_all(session: Session, user_id: int, keep_token: str | None = None) -> None:
    """改密码、停用账号后让其他设备上的会话失效。"""
    keep = _token_hash(keep_token) if keep_token else None
    for auth in session.scalars(select(AuthSession).where(AuthSession.user_id == user_id)).all():
        if auth.token_hash != keep:
            session.delete(auth)
