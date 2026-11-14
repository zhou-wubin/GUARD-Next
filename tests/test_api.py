from datetime import date

import pytest
from fastapi.testclient import TestClient

from qianshao.api.app import create_app
from qianshao import rules
from qianshao.seed import seed
from qianshao.services import auth


@pytest.fixture()
def client(session, monkeypatch):
    monkeypatch.setattr(rules, "today", lambda: date(2026, 11, 3))
    seed()
    auth.create_user(session, "tester", "test-password-1", role="admin")
    session.commit()
    c = TestClient(create_app(), headers={"X-QS": "1"})
    assert c.post("/api/auth/login", json={"username": "tester", "password": "test-password-1"}).status_code == 200
    return c


def test_brief_reflects_seed(client):
    b = client.get("/api/brief/daily").json()
    assert [i["project"]["code"] for i in b["pending"]] == ["A1"]
    assert [i["project"]["code"] for i in b["direct"]] == ["Q1"]
    assert b["compare"]["history_into_today"] == 0


def test_verify_endpoint_enforces_gate(client):
    rel = client.get("/api/relations?tier=pending").json()[0]
    res = client.post(f"/api/relations/{rel['id']}/verify", json={
        "relation_evidence": [{"kind": "proximity", "detail": "种植基地与采石点同在奈瓦沙"}],
        "disruption_evidence": {"detail": "暂无"},
    })
    assert res.status_code == 422
    assert "空间相近不计入" in res.json()["detail"]["missing"][0]

    res = client.post(f"/api/relations/{rel['id']}/reject", json={"reason": "采石点距基地 30 公里，无共用道路"})
    assert res.json()["tier"] == "rejected"
    assert client.get("/api/stats").json()["pending"] == 0


def test_patch_event_locks_labels(client):
    ev = client.get("/api/events?country=KEN").json()["items"][0]
    res = client.patch(f"/api/events/{ev['id']}", json={"severity": "high"})
    assert res.status_code == 200
    assert res.json()["labels_locked"] and res.json()["severity"] == "high"


def test_project_crud_rematches(client):
    body = {"code": "K9", "name": "测试项目", "country": "KEN", "industry": "mining",
            "dependencies": [{"kind": "site", "name": "Kedong site", "aliases": ["Kedong"]}]}
    res = client.post("/api/projects", json=body)
    assert res.status_code == 201
    pid = res.json()["id"]
    rels = client.get(f"/api/relations?project_id={pid}").json()
    assert any(r["tier"] == "pending" for r in rels)
    assert client.post("/api/projects", json=body).status_code == 409
    assert client.delete(f"/api/projects/{pid}").status_code == 204


def test_events_filters_and_static(client):
    hist = client.get("/api/events?freshness=history").json()
    assert hist["total"] == 3
    assert client.get("/api/meta").json()["countries"]["COD"] == "刚果（金）"
    assert "GUARD" in client.get("/").text
