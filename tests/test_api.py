from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from qianshao.api.app import create_app
from qianshao import rules
from qianshao.config import get_settings
from qianshao.pipeline import runner
from qianshao.pipeline.fetchers import PoliteClient
from qianshao.seed import seed, seed_newsdata_sources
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


def test_console_newsdata_flows_to_frontend(client, session, monkeypatch):
    monkeypatch.setattr(get_settings(), "newsdata_api_key", SecretStr("test-secret"))
    monkeypatch.setattr(get_settings(), "newsdata_pages_per_source", 2)
    monkeypatch.setattr(runner, "llm_enabled", lambda session: False)
    seed_newsdata_sources(session)
    session.commit()
    assert seed_newsdata_sources(session) == 0
    requested = []

    def handler(request):
        assert request.url.host == "newsdata.io"
        assert request.headers["X-ACCESS-KEY"] == "test-secret"
        assert "apikey" not in request.url.params
        codes, page = request.url.params["country"], request.url.params.get("page")
        requested.append((codes, page))
        if page is None:
            return httpx.Response(200, json={"status": "success", "nextPage": "second", "results": [
                {"title": "Kenya announces new copper mining rules", "link": "https://news.example/kenya",
                 "description": "<p>New mining permits in Kenya</p>", "language": "english"},
                {"title": "Sports results", "link": "https://news.example/unclassified", "language": "english"},
            ]})
        return httpx.Response(200, json={"status": "success", "nextPage": "third", "results": [
            {"title": "Kenya expands solar capacity", "link": "https://news.example/solar", "language": "english"},
        ]})

    with PoliteClient(transport=httpx.MockTransport(handler), respect_robots=False, delay=0) as source_client:
        assert runner.run_pipeline(trigger="schedule", source_kind="newsdata", client=source_client)
        assert runner.run_pipeline(trigger="schedule", source_kind="newsdata", client=source_client) is None

    assert set(requested) == {(codes, page) for codes in ("ao,cg,cd,gh,ci", "ke,ma,mz,za,ng", "tz,zm")
                              for page in (None, "second")}
    kenya = client.get("/api/news/latest?country=KEN").json()
    assert kenya["last_checked_at"] is not None
    assert {item["url"] for item in kenya["items"]} == {"https://news.example/kenya", "https://news.example/solar"}
    assert client.get("/api/news/latest?country=COD").json()["items"] == []
    assert len(client.get("/api/news/latest").json()["items"]) == 2

    from qianshao.api import admin

    previews = client.get("/api/admin/articles", params={"q": "copper"}).json()["items"]
    assert len(previews) == 1
    article_id = previews[0]["id"]
    detail = client.get(f"/api/admin/articles/{article_id}").json()
    assert detail["summary"] == "New mining permits in Kenya"
    assert not detail["title_zh"]
    calls = []

    def label(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(title_zh="肯尼亚公布采矿新规", summary_zh="肯尼亚推出新的采矿许可。")

    monkeypatch.setattr(admin, "make_llm_labeler", lambda **_: SimpleNamespace(exhausted=False, label=label))
    response = client.post(f"/api/admin/articles/{article_id}/chinese")
    assert response.status_code == 200
    assert response.json()["title_zh"] == "肯尼亚公布采矿新规"
    assert client.post(f"/api/admin/articles/{article_id}/chinese").status_code == 200
    assert len(calls) == 1
    assert client.get("/api/admin/articles", params={"q": "采矿新规"}).json()["total"] == 1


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
