"""Restore a separate local copy of the original GUARD installation."""

import os
import secrets
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

from dotenv import dotenv_values, set_key

from .config import ROOT

MODEL_KEYS = ("DEEPSEEK_API_KEY", "ANTHROPIC_API_KEY", "QS_LLM_PROVIDER", "QS_LLM_MODEL", "QS_LLM_ENABLED")


def restore_database(source: Path, target: Path) -> None:
    if not source.is_file():
        raise SystemExit(f"找不到旧数据库：{source}")
    if target.exists():
        raise SystemExit("本地副本已存在，已保留已有数据。")
    target.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(dir=target.parent, prefix=".guard-import-")
    os.close(descriptor)
    scratch = Path(name)
    try:
        with closing(sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True)) as old, closing(sqlite3.connect(scratch)) as copy:
            old.backup(copy)
            if copy.execute("PRAGMA integrity_check").fetchone() != ("ok",) or copy.execute("PRAGMA foreign_key_check").fetchone():
                raise SystemExit("旧数据库副本完整性检查未通过。")
            copy.execute("DELETE FROM auth_sessions")
            copy.commit()
        os.link(scratch, target)
    finally:
        scratch.unlink(missing_ok=True)


def import_model_config(source: Path, target: Path) -> int:
    if not source.is_file():
        return 0
    previous = dotenv_values(source, interpolate=False)
    current = dotenv_values(target, interpolate=False) if target.is_file() else {}
    fields = [key for key in MODEL_KEYS if previous.get(key) and key not in current]
    if fields:
        target.touch(mode=0o600, exist_ok=True)
        target.chmod(0o600)
        for key in fields:
            set_key(target, key, previous[key])
    return len(fields)


def create_local_login(database: Path, login_file: Path) -> None:
    from . import db
    from .services import auth

    db.configure(f"sqlite:///{database}")
    db.init_db()
    username = "guard-local-admin"
    password = secrets.token_urlsafe(20)
    with db.SessionLocal() as session:
        if auth.find_user(session, username):
            return
        auth.create_user(session, username, password, role="admin", display_name="本机管理员")
        descriptor = os.open(login_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
                stream.write(f"本地账号：{username}\n初始密码：{password}\n")
            session.commit()
        except BaseException:
            login_file.unlink(missing_ok=True)
            raise


def main() -> None:
    target = ROOT / "data" / "guard-next-local.db"
    login_file = ROOT / "data" / "local-login.txt"
    if login_file.exists():
        raise SystemExit("本机登录文件已存在，已保留。")
    restore_database(ROOT.parent / "data" / "qianshao.db", target)
    try:
        create_local_login(target, login_file)
    except BaseException:
        for suffix in ("", "-wal", "-shm"):
            target.with_name(target.name + suffix).unlink(missing_ok=True)
        raise
    imported = import_model_config(ROOT.parent / ".env", ROOT / ".env")
    print(f"已恢复独立本机数据库。导入模型配置项 {imported} 个。")
    if login_file.is_file():
        print(f"新增本机管理员，登录信息见 {login_file}")


if __name__ == "__main__":
    main()
