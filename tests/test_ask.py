from datetime import timedelta

from fastapi.testclient import TestClient

from qianshao.api.app import create_app
from qianshao.db import utcnow
from qianshao.models import Article, Event, Project, Relation
from qianshao.services import auth

AUTH = {"X-QS": "1"}


def test_ask_cites_local_evidence_and_excludes_drafts_and_withdrawals(session):
    day = utcnow().date()
    project = Project(code="A1", name="冷链项目", country="KEN", industry="agriculture")
    event = Event(title="肯尼亚东港临时停运", country="KEN", event_date=day, last_development_at=day,
                  articles=[Article(url="https://example.invalid/port", url_hash="port", title="港口公告")])
    wrong_country = Event(title="加纳东港临时停运", country="GHA", event_date=day, last_development_at=day)
    rejected = Event(title="肯尼亚已排除事件", country="KEN", event_date=day, last_development_at=day,
                     review_status="rejected")
    session.add_all([project, event, wrong_country, rejected])
    session.flush()
    session.add(Relation(project_id=project.id, event_id=event.id, tier="pending"))
    auth.create_user(session, "analyst", "temporary-password", role="analyst")
    auth.create_user(session, "viewer", "temporary-password", role="viewer")
    session.commit()

    app = create_app()
    viewer, analyst = (TestClient(app, headers=AUTH) for _ in range(2))
    url = "/api/v1/ask"
    country_question = {"question": "肯尼亚近 7 天有哪些风险事件？"}
    assert viewer.post(url, json=country_question).status_code == 401
    for client, role in [(viewer, "viewer"), (analyst, "analyst")]:
        assert client.post("/api/auth/login", json={"username": role, "password": "temporary-password"}).is_success
    answer = viewer.post(url, json=country_question).json()
    assert answer["filters"]["days"] == 7
    assert answer["filters"]["countries"] == ["KEN"]
    assert [row["title"] for row in answer["evidence"]] == [event.title]
    assert answer["evidence"][0]["sources"] == [{"title": "港口公告", "url": "https://example.invalid/port"}]
    assert viewer.post(url, json={"question": "火星麦田"}).json()["evidence"] == []

    draft = analyst.post("/api/v1/assessments", json={"project_id": project.id, "event_id": event.id}).json()
    review_url = f"/api/v1/decisions/{draft['decision_id']}"
    private_note = "请勿披露的草稿备注"
    review = {"revision": draft["revision"], "outcome": "confirmed", "note": private_note,
              "relationship": [{"kind": "route", "detail": "使用东港", "reference": "ROUTE-1"}],
              "disruption": {"detail": "承运商确认暂停发运", "reference": "OPS-1"}}
    revised = analyst.post(review_url + "/review", json=review).json()
    project_question = {"question": "A1 项目有哪些已发布研判？"}
    draft_answer = viewer.post(url, json=project_question)
    assert private_note not in draft_answer.text
    assert [row["category"] for row in draft_answer.json()["evidence"]] == ["项目线索"]
    published = analyst.post(review_url + "/publish", json={"revision": revised["revision"]}).json()
    result = viewer.post(url, json=project_question).json()
    assert [(row["category"], row["href"]) for row in result["evidence"]] == [
        ("已发布研判", "#/decisions?id=" + draft["decision_id"]),
    ]
    assert analyst.post(review_url + "/withdraw", json={"revision": published["revision"], "reason": "补证"}).is_success
    assert [row["category"] for row in viewer.post(url, json=project_question).json()["evidence"]] == ["项目线索"]


def test_radar_procurement_and_deadlines_use_distinct_filters(session):
    day = utcnow().date()
    for name, offset, stage in [("公路招标", 9, "tendering"), ("冷链采购公告", 2, "tendering"),
                                ("历史采购公告", -1, "tendering"), ("税收优惠政策", None, "announced")]:
        labels = {"opp_stage": stage}
        if offset is not None:
            labels["opp_deadline"] = (day + timedelta(days=offset)).isoformat()
        event = Event(title=name, country="KEN", kind="opportunity", event_date=day, last_development_at=day,
                      articles=[Article(url="https://example.invalid/" + str(offset), url_hash=str(offset), labels=labels)])
        session.add(event)
    auth.create_user(session, "viewer", "temporary-password", role="viewer")
    session.commit()

    client = TestClient(create_app(), headers=AUTH)
    assert client.post("/api/auth/login", json={"username": "viewer", "password": "temporary-password"}).is_success
    procurement = client.get("/api/radar?view=procurement").json()
    assert {row["title"] for row in procurement["items"]} == {"公路招标", "冷链采购公告", "历史采购公告"}
    deadlines = client.get("/api/radar?view=deadlines").json()
    assert [row["title"] for row in deadlines["items"]] == ["冷链采购公告", "公路招标"]
    ask = client.post("/api/v1/ask", json={"question": "最近有哪些招标采购线索？"}).json()
    assert len(ask["evidence"]) == 3
