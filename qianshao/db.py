from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings


class Base(DeclarativeBase):
    pass


def utcnow() -> datetime:
    """数据库统一存无时区的 UTC 时间，避免 SQLite / PostgreSQL 行为不一致。"""
    return datetime.now(UTC).replace(tzinfo=None)


def make_engine(url: str) -> Engine:
    kwargs: dict = {}
    is_sqlite = url.startswith("sqlite")
    if is_sqlite:
        path = url.removeprefix("sqlite:///")
        if path and path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        kwargs["connect_args"] = {"check_same_thread": False, "timeout": 30}
    engine = create_engine(url, pool_pre_ping=not is_sqlite, **kwargs)
    if is_sqlite:

        @event.listens_for(engine, "connect")
        def _sqlite_pragmas(dbapi_conn, _record):
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA journal_mode=WAL")
            cur.close()

    return engine


engine: Engine = make_engine(get_settings().database_url)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def configure(url: str) -> None:
    """切换数据库（测试用）。调用方应通过 `db.SessionLocal` 访问，而不是 from-import。"""
    global engine, SessionLocal
    engine.dispose()
    engine = make_engine(url)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def init_db() -> None:
    from . import models  # noqa: F401  注册模型

    Base.metadata.create_all(engine)
    # 兼容已部署的数据库；新增信源默认不公开，旧数据也不会自动出现在公开首页。
    if "public_listing" not in {c["name"] for c in inspect(engine).get_columns("sources")}:
        try:
            with engine.begin() as connection:
                connection.execute(text("ALTER TABLE sources ADD COLUMN public_listing BOOLEAN NOT NULL DEFAULT FALSE"))
        except DBAPIError:
            # web / worker 同时启动时，另一进程可能已经完成了这次幂等升级。
            if "public_listing" not in {c["name"] for c in inspect(engine).get_columns("sources")}:
                raise


def get_session() -> Iterator[Session]:
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
