import httpx
import pytest
from fastapi.testclient import TestClient

from qianshao.api.app import create_app
from qianshao.config import get_settings
from qianshao.models import Alert, LlmUsage, RegistrationRequest, User
from qianshao.pipeline import alerts as alerts_mod
from qianshao.pipeline.llm import BudgetedLabeler, make_llm_labeler
from qianshao.seed import seed
from qianshao.services import auth
from qianshao.services import settings as config_store

PASSWORD = "test-password-1"


@pytest.fixture()
def app(session):
    seed()
    for name, role in [("admin1", "admin"), ("op1", "operator"), ("ana1", "analyst"), ("view1", "viewer")]:
        auth.create_user(session, name, PASSWORD, role=role)
    session.commit()
    return create_app()


def client_as(app, username: str | None) -> TestClient:
    c = TestClient(app, headers={"X-QS": "1"}, follow_redirects=False)
    if username:
        assert c.post("/api/auth/login", json={"username": username, "password": PASSWORD}).status_code == 200
    return c


def test_password_hashing():
    stored = auth.hash_password("correct horse")
    assert stored.startswith("scrypt$") and "correct horse" not in stored
    assert auth.verify_password("correct horse", stored) and not auth.verify_password("wrong", stored)


def test_login_and_logout(app):
    c = client_as(app, None)
    assert c.post("/api/auth/login", json={"username": "ana1", "password": "nope-nope"}).status_code == 401
    assert c.get("/api/stats").status_code == 401
    assert c.post("/api/auth/login", json={"username": "ANA1", "password": PASSWORD}).status_code == 200  # 用户名不区分大小写
    assert c.get("/api/auth/me").json()["role"] == "analyst"
    c.post("/api/auth/logout")
    assert c.get("/api/stats").status_code == 401


def test_pages_redirect_by_role(app):
    anon = client_as(app, None)
    assert anon.get("/").status_code == 200
    assert "公开资讯" in anon.get("/").text
    assert anon.get("/admin/").headers["location"] == "/login?next=/admin/"
    assert anon.get("/login").status_code == 200
    assert client_as(app, "ana1").get("/admin/").headers["location"] == "/"  # 分析师进不了管理台
    assert client_as(app, "ana1").get("/docs").status_code == 302
    assert client_as(app, "op1").get("/admin/").status_code == 200
    assert client_as(app, "op1").get("/login?next=/admin/").headers["location"] == "/admin/"
    assert "面向非洲业务的商务智能" in anon.get("/about").text
    assert anon.get("/api/projects").status_code == 401


def test_registration_requires_admin_review(app, session):
    anon = client_as(app, None)
    operator = client_as(app, "op1")
    admin = client_as(app, "admin1")
    endpoint = "/api/auth/registration-requests"
    queue = "/api/admin/registration-requests"
    body = {"username": "Team.One", "display_name": "申请人", "organization": "测试单位", "password": PASSWORD, "role": "admin"}
    invalid = anon.post(endpoint, json=body | {"password": "secret"})
    assert invalid.status_code == 422 and "secret" not in invalid.text
    assert anon.post(endpoint, json=body).status_code == 202
    assert anon.post(endpoint, json=body | {"username": "TEAM.ONE", "password": "replacement-password"}).status_code == 202
    assert anon.post(endpoint, json=body | {"username": "admin1"}).status_code == 202
    assert anon.get(queue).status_code == 401
    assert operator.get(queue).status_code == 403
    assert anon.post("/api/auth/login", json={"username": "team.one", "password": PASSWORD}).status_code == 401
    application, = admin.get(queue).json()
    assert "password" not in application and "password_hash" not in application
    assert application["organization"] == "测试单位"
    review_url = f"{queue}/{application['id']}/review"
    assert operator.post(review_url, json={"action": "approve"}).status_code == 403
    assert admin.post(review_url, json={"action": "approve"}).json() == {"status": "approved"}
    assert admin.post(review_url, json={"action": "approve"}).status_code == 409
    assert admin.get(queue).json() == []
    assert session.get(RegistrationRequest, application["id"]).password_hash is None
    assert client_as(app, "team.one").get("/api/auth/me").json()["role"] == "client"


def test_rejected_registration_can_be_resubmitted(app, session):
    anon, admin = client_as(app, None), client_as(app, "admin1")
    endpoint = "/api/auth/registration-requests"
    queue = "/api/admin/registration-requests"
    body = {"username": "team.two", "display_name": "申请人", "organization": "测试单位", "password": PASSWORD}
    assert anon.post(endpoint, json=body).status_code == 202
    application, = admin.get(queue).json()
    review_url = f"{queue}/{application['id']}/review"
    assert admin.post(review_url, json={"action": "reject"}).json() == {"status": "rejected"}
    assert auth.find_user(session, "team.two") is None
    assert anon.post(endpoint, json=body | {"organization": "更新后的单位"}).status_code == 202
    application, = admin.get(queue).json()
    assert application["organization"] == "更新后的单位"


def test_role_permissions(app):
    viewer, analyst, operator, admin = (client_as(app, n) for n in ("view1", "ana1", "op1", "admin1"))
    assert viewer.get("/api/brief/daily").status_code == 200
    rel_id = viewer.get("/api/relations?tier=pending").json()[0]["id"]
    body = {"relation_evidence": [{"kind": "proximity", "detail": "同在奈瓦沙"}], "disruption_evidence": {"detail": "x"}}
    assert viewer.post(f"/api/relations/{rel_id}/verify", json=body).status_code == 403
    assert analyst.post(f"/api/relations/{rel_id}/verify", json=body).status_code == 422  # 过了权限，卡在证据门槛
    event_id = viewer.get("/api/events?country=KEN").json()["items"][0]["id"]
    assert analyst.patch(f"/api/events/{event_id}", json={"severity": "high"}).status_code == 403
    assert operator.patch(f"/api/events/{event_id}", json={"severity": "high"}).status_code == 200
    assert analyst.get("/api/admin/overview").status_code == 403
    assert operator.get("/api/admin/overview").status_code == 200
    assert operator.get("/api/admin/users").status_code == 403
    assert admin.get("/api/admin/users").status_code == 200


def test_reviewer_defaults_to_logged_in_user(app):
    analyst = client_as(app, "ana1")
    rel_id = analyst.get("/api/relations?tier=pending").json()[0]["id"]
    res = analyst.post(f"/api/relations/{rel_id}/reject", json={"reason": "距离 30 公里，无共用道路"})
    assert res.json()["reviewer"] == "ana1"


def test_csrf_header_required(app):
    c = client_as(app, "ana1")
    c.headers.pop("X-QS")
    assert c.post("/api/alerts/read-all").status_code == 403
    c.headers["X-QS"] = "1"
    assert c.post("/api/alerts/read-all").status_code == 200


def test_login_lockout(app):
    c = client_as(app, None)
    for _ in range(10):
        c.post("/api/auth/login", json={"username": "ana1", "password": "wrong-pass"})
    assert c.post("/api/auth/login", json={"username": "ana1", "password": PASSWORD}).status_code == 429


def test_admin_user_management(app, session):
    admin = client_as(app, "admin1")
    res = admin.post("/api/admin/users", json={"username": "new1", "password": "short", "role": "analyst"})
    assert res.status_code == 400 and "8" in res.json()["detail"]
    new = admin.post("/api/admin/users", json={"username": "new1", "password": PASSWORD, "role": "analyst"}).json()
    new_client = client_as(app, "new1")
    assert admin.patch(f"/api/admin/users/{new['id']}", json={"active": False}).status_code == 200
    assert new_client.get("/api/stats").status_code == 401  # 停用后已有登录立即失效
    me = admin.get("/api/auth/me").json()
    assert admin.patch(f"/api/admin/users/{me['id']}", json={"role": "viewer"}).status_code == 400


def test_change_own_password(app):
    c = client_as(app, "ana1")
    assert c.post("/api/auth/password", json={"old_password": "wrong", "new_password": "another-pass-2"}).status_code == 400
    assert c.post("/api/auth/password", json={"old_password": PASSWORD, "new_password": "another-pass-2"}).status_code == 200
    assert c.get("/api/stats").status_code == 200  # 当前会话保留
    fresh = TestClient(app, headers={"X-QS": "1"})
    assert fresh.post("/api/auth/login", json={"username": "ana1", "password": "another-pass-2"}).status_code == 200


def test_bootstrap_admin_from_env(session, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "admin_user", "boss")
    monkeypatch.setattr(s, "admin_password", "bootstrap-pass-1")
    user = auth.bootstrap_admin(session)
    assert user.role == "admin" and user.username == "boss"
    assert auth.bootstrap_admin(session) is None  # 已有账号后不再创建


# ---------------------------------------------------------------- 配置入库
def test_llm_settings_masked_and_used(app, session):
    op = client_as(app, "op1")
    res = op.put("/api/admin/settings/llm", json={"llm_provider": "deepseek", "deepseek_api_key": "sk-test-abcd1234",
                                                   "llm_daily_limit": 50})
    assert res.status_code == 200
    items = {i["key"]: i for i in res.json()["items"]}
    assert items["deepseek_api_key"]["value"].endswith("1234") and "sk-test" not in items["deepseek_api_key"]["value"]
    assert items["llm_daily_limit"]["source"] == "后台"
    # 留空（None）不改密钥，空字符串清除
    op.put("/api/admin/settings/llm", json={"deepseek_api_key": None})
    session.expire_all()
    assert config_store.get(session, "deepseek_api_key") == "sk-test-abcd1234"
    labeler = make_llm_labeler(session=session)
    assert labeler.limit == 50 and labeler.model == "deepseek-flash"
    assert labeler.inner.http.headers["Authorization"] == "Bearer sk-test-abcd1234"
    assert op.put("/api/admin/settings/llm", json={"llm_provider": "gpt"}).status_code == 400
    assert op.put("/api/admin/settings/llm", json={"webhook_url": "x"}).status_code == 400  # 不属于这组


class FakeLabeler:
    model = "deepseek-flash"

    def __init__(self):
        self.last_usage, self.last_error = {"input": 100, "output": 50, "cache_write": 0, "cache_read": 900}, ""

    def label(self, **kwargs):
        return "labels"


def test_daily_limit_and_usage_recorded(session):
    budget = BudgetedLabeler(FakeLabeler(), "deepseek", daily_limit=2, used_today=0)
    assert budget.label() == "labels" and budget.label() == "labels"
    assert budget.exhausted and budget.label() is None and "上限" in budget.last_error
    row = session.query(LlmUsage).one()
    assert (row.calls, row.input_tokens, row.cache_read_tokens) == (2, 200, 1800)


def test_push_respects_configured_kinds(session, monkeypatch):
    sent = []
    monkeypatch.setattr(alerts_mod.httpx, "post", lambda url, json, timeout: sent.append(json) or httpx.Response(
        200, request=httpx.Request("POST", url)))
    alert = Alert(kind="watch", dedup_key="t1", title="t", body={"hit": "", "tier": "", "action": ""})
    assert not alerts_mod.push(alert, session)  # 没配地址
    config_store.update(session, {"webhook_url": "https://hooks.example/x", "push_kinds": ["strong"]})
    assert not alerts_mod.push(alert, session)  # 关注级别默认不推
    config_store.update(session, {"push_kinds": ["strong", "watch"]})
    assert alerts_mod.push(alert, session) and sent[0]["msgtype"] == "text"


def test_admin_overview_and_relabel_preview(app):
    op = client_as(app, "op1")
    o = op.get("/api/admin/overview").json()
    assert o["sources"]["total"] >= 1 and "llm" in o and o["worker"]["stale"]
    plan = op.post("/api/admin/relabel/preview", json={"use_llm": False}).json()
    assert plan["llm_calls_planned"] == 0 and plan["events_protected"] >= 1
    assert op.get("/api/admin/sources").status_code == 200
    assert client_as(app, "ana1").get("/api/admin/sources").status_code == 403
