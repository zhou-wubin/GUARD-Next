from datetime import date

from fastapi.testclient import TestClient

from qianshao import taxonomy
from qianshao.api.app import create_app
from qianshao.country_profiles import profile
from qianshao.models import KnowledgeClause
from qianshao.seed_knowledge import seed
from qianshao.services import auth, knowledge, legal_catalog


def test_cached_catalog_keeps_commits_and_country_scope():
    kenya = legal_catalog.search("KEN", "肯尼亚土地登记")
    ghana = legal_catalog.search("GHA", "加纳增值税登记")
    assert (kenya["count"], ghana["count"]) == (28, 667)
    assert any("Land Registration" in row["title"] for row in kenya["matches"])
    assert "2025" in ghana["matches"][0]["title"]
    assert all("/blob/" + ghana["revision"] + "/" in row["url"] for row in ghana["matches"])
    assert set(legal_catalog.load_catalog()) == set(taxonomy.COUNTRY_ZH)
    for iso in taxonomy.COUNTRY_ZH:
        assert profile(iso) and legal_catalog.coverage(iso)["count"] > 0
        assert any("/members/profile/" in item["url"] for item in legal_catalog.country_sources(iso))
    assert legal_catalog.search("RWA", "VAT")["matches"]
    assert legal_catalog.search("TUN", "突尼斯海关")["matches"]
    assert legal_catalog.search("CPV", "佛得角宪法")["matches"]


def test_research_separates_date_scoped_evidence_and_catalog(session):
    assert seed() == 9
    assert seed() == 0
    auth.create_user(session, "viewer", "temporary-password", role="viewer")
    auth.create_user(session, "analyst", "temporary-password", role="analyst")
    session.add(KnowledgeClause(country="GHA", topic="tax", title="VAT 内部备忘", authority="内部研究",
                                reference="内部备忘", url="", body="VAT 内部待复核数据", source_type="internal"))
    session.commit()

    clients = [TestClient(create_app(), headers={"X-QS": "1"}) for _ in range(2)]
    url = "/api/v1/ask/research"
    question = {"question": "加纳增值税 VAT 登记门槛", "country": "GHA", "topic": "tax", "as_of": "2025-12-31"}
    assert clients[0].post(url, json=question).status_code == 401
    for client, role in zip(clients, ("viewer", "analyst")):
        assert client.post("/api/auth/login", json={"username": role, "password": "temporary-password"}).is_success
        assert client.get("/api/admin/knowledge").status_code == 403

    historical = clients[0].post(url, json=question).json()
    assert historical["evidence"] == []
    assert historical["catalog"]["matches"]
    question["as_of"] = "2026-01-01"
    public = clients[0].post(url, json=question).json()
    assert [row["authority"] for row in public["evidence"]] == ["Ghana Revenue Authority"]
    analyst = clients[1].post(url, json=question).json()
    assert {row["source_type"] for row in analyst["evidence"]} == {"internal", "official"}


def test_catalog_and_internal_content_stay_out_of_deepseek(session, monkeypatch):
    seed()
    session.add(KnowledgeClause(country="GHA", topic="tax", title="VAT 内部备忘", authority="内部研究",
                                reference="内部备忘", url="https://gra.gov.gh/", body="VAT 内部待复核数据",
                                source_type="internal"))
    session.commit()
    calls = []

    def deepseek_request(key, path, payload):
        assert key == "test-key"
        calls.append((path, payload))
        if path.endswith("/search"):
            return {"results": [{"url": "https://gra.gov.gh.example.org/", "snippet": "排除未配置来源"}]}
        assert "内部待复核数据" not in str(payload)
        assert "LawCodex" not in str(payload)
        return {"choices": [{"finish_reason": "stop", "message": {
            "content": '{"points":[{"text":"缺少对应依据的陈述","citations":[999]}],"gaps":[]}',
        }}]}

    monkeypatch.setattr(knowledge, "get_all", lambda _: {"deepseek_api_key": "test-key", "llm_provider": "deepseek", "llm_model": "test-model"})
    monkeypatch.setattr(knowledge, "deepseek_request", deepseek_request)
    result = knowledge.answer(session, question="加纳 VAT 增值税登记", country="GHA", topic="tax",
                              as_of=date(2026, 11, 13), use_model=True, web_query="VAT threshold", include_internal=True)
    assert [path for path, _ in calls] == ["/v1/tools/search", "/chat/completions"]
    assert calls[0][1]["query"].startswith("VAT threshold site:")
    assert result["mode"] == "sources"
    assert result["points"] == []
    assert all(row["origin"] != "web" for row in result["evidence"])


def test_single_chat_infers_scope_and_accepts_followups(session):
    seed()
    auth.create_user(session, "viewer", "temporary-password", role="viewer")
    session.commit()
    client = TestClient(create_app(), headers={"X-QS": "1"})
    endpoint = "/api/v1/ask/chat"
    body = {"question": "增值税登记门槛是多少？", "on": "2026-11-14"}
    assert client.post(endpoint, json=body).status_code == 401
    assert client.post("/api/auth/login", json={"username": "viewer", "password": "temporary-password"}).is_success

    missing_country = client.post(endpoint, json=body).json()
    assert missing_country["kind"] == "clarification"
    assert "哪个国家" in missing_country["answer"]
    kenya = client.post(endpoint, json={**body, "question": "肯尼亚", "context": missing_country["context"]}).json()
    assert kenya["kind"] == "research"
    assert kenya["keywords"] == ["增值税", "登记门槛"]
    assert len(kenya["research"]["evidence"]) == 2

    ghana = client.post(endpoint, json={**body, "question": "那加纳呢？", "context": kenya["context"]}).json()
    assert ghana["context"]["country"] == "GHA"
    assert ghana["keywords"] == kenya["keywords"]
    assert len(ghana["research"]["evidence"]) == 1
    historical = client.post(endpoint, json={**body, "question": "2025年12月31日呢？", "context": ghana["context"]}).json()
    assert historical["research"]["as_of"] == "2025-12-31"
    assert not historical["research"]["evidence"]

    labor = client.post(endpoint, json={**body, "question": "加纳员工带薪年假多少天？"}).json()
    assert labor["topic_label"] == "用工"
    assert labor["research"]["evidence"][0]["authority"] == "Parliament of Ghana"
    intel = client.post(endpoint, json={**body, "question": "最近有哪些招标采购线索？"}).json()
    assert intel["kind"] == "intel"

    uganda = client.post(endpoint, json={**body, "question": "乌干达公司怎么注册？"}).json()
    assert uganda["research"]["evidence"][0]["authority"] == "Uganda Registration Services Bureau"
    cape_verde = client.post(endpoint, json={**body, "question": "佛得角的国别资料"}).json()
    assert cape_verde["kind"] == "profile" and cape_verde["profile"]["currency_code"] == "CVE"
    comoros = client.post(endpoint, json={**body, "question": "那科摩罗呢？", "context": cape_verde["context"]}).json()
    assert comoros["kind"] == "profile" and comoros["country"] == "COM"
    assert client.get("/api/atlas/COM").json()["knowledge"]["public_clauses"] == 0
