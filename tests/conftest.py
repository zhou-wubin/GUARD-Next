import pytest

from qianshao import db
from qianshao.services import settings as config_store
from qianshao.services import taxonomy_store


@pytest.fixture(autouse=True)
def isolated_db(tmp_path):
    """每个测试一个全新的库，并清掉配置缓存、恢复默认词典，避免读到开发库或上一个测试的改动。"""
    db.configure(f"sqlite:///{tmp_path / 'test.db'}")
    db.init_db()
    config_store.invalidate()
    taxonomy_store.reset_cache()
    yield
    config_store.invalidate()
    taxonomy_store.reset_cache()


@pytest.fixture()
def session(isolated_db):
    with db.SessionLocal() as s:
        yield s
