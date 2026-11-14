from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from qianshao import taxonomy as tx
from qianshao.api.app import create_app
from qianshao.db import utcnow
from qianshao.models import Event, TermOverride
from qianshao.pipeline.labeler import rule_label
from qianshao.rules import freshness
from qianshao.seed import seed
from qianshao.services import auth, taxonomy_store
from qianshao.services import settings as config_store

PASSWORD = "test-password-1"


# ---------------------------------------------------------------- 词典覆盖
def test_add_and_remove_terms(session):
    title = "Marauders loot mine convoy"  # 默认词典里没有 marauder / loot
    assert "public_security" not in rule_label(title, "", None).risk_tags
    taxonomy_store.save(session, "risk_tag", "public_security", ["marauder*", "loot*"], [], "op")
    session.commit()
    taxonomy_store.ensure_fresh(session)
    assert "public_security" in rule_label(title, "", None).risk_tags

    # 移除默认词：gunmen 不再算公共安全
    assert tx.RISK.find("Gunmen") == ["public_security"]
    taxonomy_store.save(session, "risk_tag", "public_security", ["marauder*"], ["gunmen"], "op")
    session.commit()
    taxonomy_store.ensure_fresh(session)
    assert tx.RISK.find("Gunmen") == []

    # 改回和默认一致：覆盖记录被删除，恢复默认
    taxonomy_store.save(session, "risk_tag", "public_security", [], [], "op")
    session.commit()
    taxonomy_store.ensure_fresh(session)
    assert session.query(TermOverride).count() == 0 and tx.RISK.find("Gunmen") == ["public_security"]


def test_new_place_and_org(session):
    labels = rule_label("Flooding hits Nyakafuru Gold Fields", "", None)  # 默认地名库里没有这个矿区
    assert labels.countries == []
    taxonomy_store.save(session, "place", "Nyakafuru Gold Fields", ["Nyakafuru goldfield"], [], "op",
                        meta={"country": "TZA", "zh": "尼亚卡富鲁金矿区"}, create=True)
    taxonomy_store.save(session, "org", "Shaanxi Mining", ["Shaanxi Mining", "陕西矿业"], [], "op", create=True)
    session.commit()
    taxonomy_store.ensure_fresh(session)
    labels = rule_label("Flooding hits Nyakafuru Gold Fields operated by Shaanxi Mining", "", None)
    assert labels.countries == ["TZA"] and "Nyakafuru Gold Fields" in labels.locations
    assert "Shaanxi Mining" in labels.organizations


@pytest.mark.parametrize("group,key,kwargs,message", [
    ("risk_tag", "nonexistent", {}, "没有这个条目"),
    ("risk_tag", "public_security", {"create": True}, "不能新增"),
    ("place", "Somewhere", {"create": True, "meta": {}}, "所属国家"),
    ("org", "Empty Org", {"create": True}, "至少填一种写法"),
    ("place", "Nairobi", {"create": True, "meta": {"country": "KEN"}}, "已有条目"),
])
def test_save_validation(session, group, key, kwargs, message):
    with pytest.raises(ValueError, match=message):
        taxonomy_store.save(session, group, key, kwargs.pop("added", []), [], "op", **kwargs)


def test_term_validation():
    assert tx.validate_term("  kidnap* ") == "kidnap*"
    for bad in ["", "*", "a", "x" * 61]:
        with pytest.raises(ValueError):
            tx.validate_term(bad)


def test_worker_process_picks_up_changes(session):
    """模拟另一个进程：本进程词典是旧的，ensure_fresh 发现签名变化后重新加载。"""
    taxonomy_store.ensure_fresh(session)
    session.add(TermOverride(group="china", key="china", added=["Huawei"], removed=[]))
    session.commit()
    assert tx.CHINA.find("Huawei") == []  # 还没加载
    taxonomy_store.ensure_fresh(session)
    assert tx.CHINA.find("Huawei") == ["china"]


def test_listing_marks_modified(session):
    taxonomy_store.save(session, "mechanism", "port", ["quay"], [], "op")
    session.commit()
    listing = taxonomy_store.listing(session)
    mech = next(g for g in listing["groups"] if g["group"] == "mechanism")
    port = next(i for i in mech["items"] if i["key"] == "port")
    assert mech["modified"] == 1 and port["added"] == ["quay"] and "quay" in port["effective"]


# ---------------------------------------------------------------- 业务规则参数
def test_freshness_days_from_settings(session):
    ev = Event(title="x", event_date=utcnow().date() - timedelta(days=40), last_development_at=utcnow().date() - timedelta(days=40))
    assert freshness(ev) == "history"
    config_store.update(session, {"freshness_days": 60}, user="op")
    session.commit()
    config_store.invalidate()
    assert freshness(ev) == "current"
    config_store.reset(session, ["freshness_days"])
    session.commit()
    assert freshness(ev) == "history"


def test_cross_border_mechanisms_setting(session):
    from qianshao.models import Dependency, Project
    from qianshao.pipeline.matcher import match_event

    p = Project(code="T1", name="t", country="KEN", industry="agriculture",
                dependencies=[Dependency(kind="port", name="Mombasa berth", mechanism="port")])
    ev = Event(title="达累斯萨拉姆港拥堵", country="TZA", countries=["TZA"], industry="infrastructure", mechanisms=["port"],
               event_date=utcnow().date(), last_development_at=utcnow().date())
    session.add_all([p, ev])
    session.flush()
    assert match_event(session, ev) == []  # 默认港口不跨国
    config_store.update(session, {"cross_border_mechanisms": ["aviation", "port"]})
    session.commit()
    config_store.invalidate()
    assert [r.tier for r, _ in match_event(session, ev)] == ["indirect"]


def test_china_safety_net_toggle(session):
    from qianshao.pipeline.labeler import coerce_llm_output, merge_llm

    data = coerce_llm_output({"relevant": False, "kind": "risk", "countries": ["KEN"], "primary_country": "KEN",
                              "china_related": True, "industry": "other", "severity": "watch"})
    base = rule_label("x", "", None)
    assert merge_llm(base, data).relevant
    config_store.update(session, {"china_safety_net": False})
    session.commit()
    config_store.invalidate()
    assert not merge_llm(base, data).relevant


# ---------------------------------------------------------------- 接口
@pytest.fixture()
def clients(session):
    seed()
    auth.create_user(session, "op1", PASSWORD, role="operator")
    auth.create_user(session, "ana1", PASSWORD, role="analyst")
    session.commit()
    app = create_app()

    def login(name):
        c = TestClient(app, headers={"X-QS": "1"})
        assert c.post("/api/auth/login", json={"username": name, "password": PASSWORD}).status_code == 200
        return c

    return login("op1"), login("ana1")


def test_taxonomy_api(clients):
    op, analyst = clients
    assert analyst.get("/api/admin/taxonomy").status_code == 403
    groups = {g["group"]: g for g in op.get("/api/admin/taxonomy").json()["groups"]}
    assert {"risk_tag", "place", "org", "country"} <= set(groups)
    res = op.put("/api/admin/taxonomy/risk_tag/public_security", json={"added": ["banditry"], "removed": []})
    assert res.status_code == 200
    tried = op.post("/api/admin/taxonomy/try", json={"title": "Banditry surges near Kenyan Chinese-run quarry"}).json()
    assert "public_security" in tried["labels"]["risk_tags"]
    assert any("banditry" in hit.lower() for hit in tried["hits"]["风险标签"])
    assert op.put("/api/admin/taxonomy/risk_tag/public_security", json={"added": ["*"]}).status_code == 400
    new = op.post("/api/admin/taxonomy/place", json={"key": "Kamoto", "terms": ["Kamoto mine"], "meta": {"country": "COD", "zh": "卡莫托"}})
    assert new.status_code == 201
    assert op.delete("/api/admin/taxonomy/place/Kamoto").status_code == 200
    assert op.delete("/api/admin/taxonomy/risk_tag/public_security").status_code == 200
    groups = {g["group"]: g for g in op.get("/api/admin/taxonomy").json()["groups"]}
    assert groups["risk_tag"]["modified"] == 0 and groups["place"]["modified"] == 0


def test_rules_settings_api(clients):
    op, analyst = clients
    assert analyst.get("/api/admin/settings/rules").status_code == 403
    items = {i["key"]: i for i in op.get("/api/admin/settings/rules").json()["items"]}
    assert items["freshness_days"]["value"] == 30 and items["cluster_threshold"]["default"] == 0.35
    assert items["cross_border_mechanisms"]["choice_labels"]["aviation"] == "航空运输"
    assert op.put("/api/admin/settings/rules", json={"cluster_threshold": 1.5}).status_code == 400
    res = op.put("/api/admin/settings/rules", json={"cluster_threshold": 0.5, "freshness_days": 45}).json()
    items = {i["key"]: i for i in res["items"]}
    assert items["cluster_threshold"]["value"] == 0.5 and items["freshness_days"]["source"] == "后台"
    res = op.post("/api/admin/settings/rules/reset", json={"keys": ["freshness_days"]}).json()
    assert {i["key"]: i for i in res["items"]}["freshness_days"]["value"] == 30
    assert op.post("/api/admin/settings/rules/reset", json={"keys": ["webhook_url"]}).status_code == 400
