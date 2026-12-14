import os

import pytest
from sqlalchemy import event

# 收集与测试阶段仅在测试进程内隔离宿主 QS_*、模型 Key、大小写代理变量及根目录 .env，不修改系统代理或业务 HTTP 客户端。
_ISOLATED_ENV_KEYS = {
    "ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "DASHSCOPE_API_KEY", "EMBEDDING_API_KEY",
    "HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    "http_proxy", "https_proxy", "all_proxy", "no_proxy",
}
for _key in [k for k in os.environ if k.startswith("QS_") or k in _ISOLATED_ENV_KEYS]:
    os.environ.pop(_key, None)
os.environ["QS_DATABASE_URL"] = "sqlite:///:memory:"

from qianshao import config  # noqa: E402

config.Settings.model_config["env_file"] = None
config.Settings.model_rebuild(force=True)
config.get_settings.cache_clear()

from qianshao import db  # noqa: E402
from qianshao.services import settings as config_store  # noqa: E402
from qianshao.services import taxonomy_store  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_db(tmp_path):
    """每个测试一个全新的临时库，关闭临时库落盘同步并在结束时释放连接池，同时重置配置与词典缓存。"""
    db.configure(f"sqlite:///{tmp_path / 'test.db'}")

    @event.listens_for(db.engine, "connect")
    def _ephemeral_sqlite_pragmas(dbapi_conn, _record):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA synchronous=OFF")
        cur.close()

    db.init_db()
    config_store.invalidate()
    taxonomy_store.reset_cache()
    try:
        yield
    finally:
        config_store.invalidate()
        taxonomy_store.reset_cache()
        db.engine.dispose()


@pytest.fixture()
def session(isolated_db):
    with db.SessionLocal() as s:
        yield s
