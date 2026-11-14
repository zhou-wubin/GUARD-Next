from datetime import datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from qianshao import taxonomy as tx
from qianshao.api.app import create_app
from qianshao.db import utcnow
from qianshao.models import (Alert, Article, AuditLog, CorrectionSuggestion, Dependency, Event, LlmUsage, Project,
                             Relation, Source)
from qianshao.pipeline.cluster import assign
from qianshao.pipeline.fetchers import url_hash
from qianshao.pipeline.labeler import rule_label
from qianshao.seed import seed
from qianshao.services import auth, quality
from qianshao.services import settings as config_store

PASSWORD = "test-password-1"
TODAY = utcnow().date()


@pytest.fixture()
def clients(session):
    seed()
    for name, role in [("op1", "operator"), ("ana1", "analyst"), ("view1", "viewer")]:
        auth.create_user(session, name, PASSWORD, role=role)
    session.commit()
    app = create_app()

    def login(name):
        c = TestClient(app, headers={"X-QS": "1"})
        assert c.post("/api/auth/login", json={"username": name, "password": PASSWORD}).status_code == 200
        return c

    return {n: login(n) for n in ("op1", "ana1", "view1")}


def _kenya_event(client) -> dict:
    return client.get("/api/events?country=KEN").json()["items"][0]


# ---------------------------------------------------------------- 纠错建议
def test_suggestion_accept_flow(clients, session):
    ana, op, viewer = clients["ana1"], clients["op1"], clients["view1"]
    ev = _kenya_event(ana)
    body = {"changes": {"severity": "high", "risk_tags": list(reversed(ev["risk_tags"]))}, "reason": "报道提到有人受伤"}
    assert viewer.post(f"/api/events/{ev['id']}/suggestions", json=body).status_code == 403
    no_change = {"changes": {"risk_tags": list(reversed(ev["risk_tags"]))}, "reason": "顺序不同不算改动"}
    assert ana.post(f"/api/events/{ev['id']}/suggestions", json=no_change).status_code == 400
    assert ana.post(f"/api/events/{ev['id']}/suggestions", json=body | {"reason": " "}).status_code == 400
    assert ana.post(f"/api/events/{ev['id']}/suggestions", json=body).status_code == 201

    pending = op.get("/api/admin/quality/suggestions").json()
    assert len(pending) == 1 and pending[0]["changes"] == {"severity": "high"}  # 只留真正想改的字段
    assert pending[0]["current"]["severity"] == ev["severity"]
    assert ana.post(f"/api/admin/quality/suggestions/{pending[0]['id']}/accept", json={}).status_code == 403
    res = op.post(f"/api/admin/quality/suggestions/{pending[0]['id']}/accept", json={"note": "同意"}).json()
    assert res["status"] == "accepted"
    detail = ana.get(f"/api/events/{ev['id']}").json()
    assert detail["severity"] == "high" and detail["labels_locked"]
    assert detail["suggestions"][0]["status"] == "accepted"
    assert op.post(f"/api/admin/quality/suggestions/{pending[0]['id']}/reject", json={}).status_code == 409
    actions = [a.action for a in session.query(AuditLog).order_by(AuditLog.id)]
    assert actions[-2:] == ["suggestion.create", "suggestion.accept"]


def test_suggestion_reject_keeps_labels(clients):
    ana, op = clients["ana1"], clients["op1"]
    ev = _kenya_event(ana)
    ana.post(f"/api/events/{ev['id']}/suggestions", json={"changes": {"kind": "opportunity"}, "reason": "这是招商"})
    sug = op.get("/api/admin/quality/suggestions").json()[0]
    assert op.post(f"/api/admin/quality/suggestions/{sug['id']}/reject", json={"note": "不是机会"}).json()["status"] == "rejected"
    assert ana.get(f"/api/events/{ev['id']}").json()["kind"] == "risk"


# ---------------------------------------------------------------- 合并 / 拆分
def _source(session, name):
    s = Source(name=name, kind="rss", url=f"https://{name}.example/rss", credibility="mainstream")
    session.add(s)
    session.flush()
    return s


def _article(session, src, url, title, body):
    now = datetime.combine(TODAY, datetime.min.time())
    art = Article(source_id=src.id, url=url, url_hash=url_hash(url), domain=httpx.URL(url).host, title=title,
                  content=body, published_at=now)
    session.add(art)
    session.flush()
    ev, _ = assign(session, art, rule_label(title, body, now), src)
    return art, ev


@pytest.fixture()
def two_events(session):
    a, b = _source(session, "a"), _source(session, "b")
    session.add(Project(code="Q9", name="采石", country="KEN", industry="mining",
                        dependencies=[Dependency(kind="site", name="Kedong 作业点", aliases=["Kedong"])]))
    session.flush()
    art1, ev1 = _article(session, a, "https://a.example/1", "Residents protest pollution at Chinese quarry in Kedong, Naivasha",
                         "Residents protested dust at the Kedong quarry; NEMA issued a stop order.")
    art2, ev2 = _article(session, b, "https://b.example/2", "Court halts Kenyan building works after collapse in Nairobi",
                         "A court halted construction after a building collapse in Nairobi; workers protested.")
    from qianshao.pipeline.runner import process_events
    process_events(session, {ev1.id: "created", ev2.id: "created"})
    session.commit()
    assert ev1.id != ev2.id
    return ev1, ev2


def test_merge_moves_articles_relations_and_alerts(session, two_events):
    ev1, ev2 = two_events
    rel = session.query(Relation).filter_by(event_id=ev1.id).one()
    rel.tier, rel.reviewed_at = "rejected", utcnow()  # 人工结论要跟着过去
    session.commit()
    alert_ids = [a.id for a in session.query(Alert).filter_by(event_id=ev1.id)]
    ev1_id, ev2_id = ev1.id, ev2.id
    quality.merge_events(session, ev2, [ev1])
    session.commit()
    session.expire_all()
    target = session.get(Event, ev2_id)
    assert session.get(Event, ev1_id) is None
    assert target.article_count == 2 and target.source_count == 2 and target.labels_locked
    assert {"Kedong", "Naivasha"} <= set(target.locations)
    rels = session.query(Relation).filter_by(event_id=ev2_id, project_id=rel.project_id).all()
    assert len(rels) == 1 and rels[0].tier == "rejected"
    assert all(session.get(Alert, i).event_id == ev2_id for i in alert_ids)


def test_merge_rejects_mixed_kinds(session, two_events):
    ev1, ev2 = two_events
    ev2.kind = "opportunity"
    with pytest.raises(ValueError, match="不能合并"):
        quality.merge_events(session, ev1, [ev2])


def test_split_creates_new_event(session, two_events):
    ev1, ev2 = two_events
    quality.merge_events(session, ev2, [ev1])
    session.commit()
    kedong = next(a for a in ev2.articles if "Kedong" in a.title)
    new = quality.split_event(session, ev2, [kedong.id])
    session.commit()
    assert new.article_count == 1 and ev2.article_count == 1 and new.labels_locked and ev2.labels_locked
    assert new.country == "KEN" and "Kedong" in new.locations
    assert any(r.project.code == "Q9" for r in new.relations)  # 拆出来的事件重新匹配项目
    with pytest.raises(ValueError, match="不能把全部报道"):
        quality.split_event(session, new, [kedong.id])


def test_duplicate_candidates(session):
    for title in ("赞比亚铜带省矿山发生塌方事故，三名矿工遇难", "赞比亚铜带省矿山塌方事故致三名矿工遇难"):
        session.add(Event(title=title, country="ZMB", countries=["ZMB"], event_date=TODAY, last_development_at=TODAY))
    session.add(Event(title="肯尼亚港口罢工", country="KEN", countries=["KEN"], event_date=TODAY, last_development_at=TODAY))
    session.commit()
    pairs = quality.duplicate_candidates(session)
    assert len(pairs) == 1 and pairs[0]["score"] >= 0.3 and "赞比亚" in pairs[0]["a"]["title"]


# ---------------------------------------------------------------- 操作日志与回滚
def test_settings_change_is_logged_and_revertible(clients, session):
    op = clients["op1"]
    op.put("/api/admin/settings/rules", json={"freshness_days": 45})
    logs = op.get("/api/admin/audit?action=settings").json()["items"]
    assert logs[0]["revertible"] and "新鲜度天数 30 → 45" in logs[0]["summary"]
    res = op.post(f"/api/admin/audit/{logs[0]['id']}/revert")
    assert res.status_code == 200
    session.expire_all()
    config_store.invalidate()
    assert config_store.get(session, "freshness_days") == 30
    assert op.post(f"/api/admin/audit/{logs[0]['id']}/revert").status_code == 409  # 已回滚过


def test_only_latest_change_can_be_reverted(clients):
    op = clients["op1"]
    op.put("/api/admin/settings/rules", json={"cluster_threshold": 0.4})
    op.put("/api/admin/settings/rules", json={"cluster_threshold": 0.5})
    first, second = sorted(op.get("/api/admin/audit?action=settings").json()["items"], key=lambda x: x["id"])
    res = op.post(f"/api/admin/audit/{first['id']}/revert")
    assert res.status_code == 409 and str(second["id"]) in res.json()["detail"]
    assert op.post(f"/api/admin/audit/{second['id']}/revert").status_code == 200


def test_secret_values_never_logged(clients, session):
    clients["op1"].put("/api/admin/settings/llm", json={"deepseek_api_key": "sk-secret-value-9876"})
    log = session.query(AuditLog).filter_by(action="settings.update").one()
    assert "sk-secret" not in str(log.before) + str(log.after) + log.summary
    assert "DeepSeek API Key 已修改" in log.summary


def test_taxonomy_change_revert(clients):
    op = clients["op1"]
    op.put("/api/admin/taxonomy/china/china", json={"added": ["Huawei"], "removed": []})
    assert tx.CHINA.find("Huawei") == ["china"]
    log = op.get("/api/admin/audit?action=taxonomy").json()["items"][0]
    assert op.post(f"/api/admin/audit/{log['id']}/revert").status_code == 200
    assert tx.CHINA.find("Huawei") == []


def test_audit_records_front_actions(clients, session):
    ana = clients["ana1"]
    rel_id = ana.get("/api/relations?tier=pending").json()[0]["id"]
    ana.post(f"/api/relations/{rel_id}/reject", json={"reason": "距离太远"})
    log = session.query(AuditLog).filter_by(action="relation.reject").one()
    assert log.username == "ana1" and not log.revertible and "距离太远" in log.summary
    assert clients["ana1"].get("/api/admin/audit").status_code == 403


# ---------------------------------------------------------------- 费用与用量
def test_usage_dashboard(clients, session):
    session.add_all([
        LlmUsage(day=TODAY, provider="deepseek", model="deepseek-flash", calls=100, failures=2, input_tokens=100_000,
                 output_tokens=50_000, cache_write_tokens=0, cache_read_tokens=400_000),
        LlmUsage(day=TODAY - timedelta(days=3), provider="deepseek", model="deepseek-flash", calls=50, failures=0,
                 input_tokens=50_000, output_tokens=25_000, cache_write_tokens=0, cache_read_tokens=0),
    ])
    session.commit()
    op = clients["op1"]
    d = op.get("/api/admin/usage/dashboard?days=7").json()
    assert len(d["days"]) == 7 and d["days"][-1]["llm_calls"] == 100
    today_cost = (100_000 * 0.30 + 50_000 * 1.20 + 400_000 * 0.006) / 1_000_000
    assert abs(d["totals"]["today_cost"] - round(today_cost, 4)) < 1e-6
    assert d["totals"]["period_calls"] == 150 and d["by_model"][0]["calls"] == 150
    assert clients["ana1"].get("/api/admin/usage/dashboard").status_code == 403
