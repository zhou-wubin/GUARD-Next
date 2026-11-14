from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from qianshao import db
from qianshao.api.app import create_app
from qianshao.models import Article, DecisionAccessKey, Dependency, Event, Project, Relation
from qianshao.services import auth

PREFIX = "/api/v1"


@pytest.fixture()
def fixture(session):
    day = db.utcnow().date()
    event = Event(title="东港码头临时暂停装卸", country="KEN", event_date=day, last_development_at=day,
                  articles=[Article(url="https://example.invalid/notice", url_hash="notice", title="停运公告")])
    primary = Project(code="P1", name="冷链项目", country="KEN", industry="agriculture",
                      dependencies=[Dependency(kind="route", name="东港码头")])
    other = Project(code="P2", name="另一个项目", country="KEN", industry="agriculture")
    session.add_all([primary, other, event])
    session.flush()
    session.add(Relation(project_id=primary.id, event_id=event.id, tier="pending"))
    for username, role in [("owner", "admin"), ("observer", "viewer")]:
        auth.create_user(session, username, "fixture-password", role=role)
    session.commit()
    app = create_app()
    clients = [TestClient(app, headers={"X-QS": "1"}) for _ in range(3)]
    for client, username in zip(clients, ["owner", "observer"]):
        assert client.post("/api/auth/login", json={"username": username, "password": "fixture-password"}).status_code == 200
    return (*clients, primary, other, event)


def assessment(client, project, event):
    return client.post(PREFIX + "/assessments", json={"project_id": project.id, "event_id": event.id})


def review_body(revision, kind="route"):
    return {"revision": revision, "outcome": "confirmed", "note": "已核对承运商记录",
            "relationship": [{"kind": kind, "detail": "本项目货物经该码头发运", "reference": "BOL-001"}],
            "disruption": {"detail": "装卸延迟 48 小时", "reference": "OPS-002"}}


def test_publication_is_versioned_and_project_scoped(fixture, session):
    owner, observer, external, project, other, event = fixture
    assert len(owner.get(PREFIX + "/assessment-candidates").json()) == 1
    assert len(owner.get("/api/brief/daily").json()["pending"]) == 1
    assert assessment(observer, project, event).status_code == 403
    draft = assessment(owner, project, event).json()
    assert draft["match"]["tier"] == "pending"
    assert draft["sources"][0]["title"] == "停运公告"
    assert assessment(owner, project, event).json()["revision"] == draft["revision"] == 1
    assert owner.get(PREFIX + "/assessment-candidates").json() == []
    assert owner.get("/api/brief/daily").json()["pending"] == []
    path = PREFIX + "/decisions/" + draft["decision_id"]
    assert observer.get(path).status_code == 404
    assert observer.get(PREFIX + "/decisions").json() == []
    assert external.get(path).status_code == 401

    key_data = {"project_id": project.id, "label": "CRM"}
    assert observer.post(PREFIX + "/integration/keys", json=key_data).status_code == 403
    key = owner.post(PREFIX + "/integration/keys", json=key_data).json()
    assert "token" not in owner.get(PREFIX + "/integration/keys").json()[0]
    assert session.get(DecisionAccessKey, key["key_id"]).digest != key["token"]
    bearer = {"Authorization": "Bearer " + key["token"]}
    assert external.get(path, headers=bearer).status_code == 404
    assert external.get(PREFIX + "/decisions", headers=bearer).status_code == 401
    assert external.post(path + "/publish", json={"revision": 1}, headers=bearer).status_code == 401
    assert owner.post(path + "/publish", json={"revision": 1}).status_code == 409
    assert owner.post(path + "/review", json=review_body(1, "proximity")).status_code == 422
    assert owner.post(path + "/review", json=review_body(1) | {"disruption": None}).status_code == 422
    reviewed = owner.post(path + "/review", json=review_body(1) | {"by": "someone_else"}).json()
    assert reviewed["review"]["by"] == "owner"
    assert reviewed["revision"] == 2
    assert owner.post(path + "/publish", json={"revision": 1}).status_code == 409
    assert observer.get(path).status_code == 404
    published = owner.post(path + "/publish", json={"revision": 2}).json()
    assert published["status"] == "published" and published["revision"] == 3
    assert assessment(owner, project, event).json() == published
    assert observer.get(path).json() == published
    client_read = external.get(path, headers=bearer)
    assert client_read.json() == published
    assert client_read.headers["Cache-Control"] == "no-store"
    assert observer.get(PREFIX + "/decisions", params={"project_id": project.id, "publication": "published"}).json() == [published]

    other_id = assessment(owner, other, event).json()["decision_id"]
    other_path = PREFIX + "/decisions/" + other_id
    assert owner.post(other_path + "/review", json=review_body(1)).status_code == 200
    assert owner.post(other_path + "/publish", json={"revision": 2}).status_code == 200
    assert external.get(other_path, headers=bearer).status_code == 404
    assert external.get(path + "/history", headers=bearer).status_code == 401
    withdrawn = owner.post(path + "/withdraw", json={"revision": 3, "reason": "承运商补交新记录"}).json()
    assert withdrawn["status"] == "withdrawn"
    refreshed = assessment(owner, project, event).json()
    assert refreshed["decision_id"] == draft["decision_id"] and refreshed["revision"] == 5
    assert owner.get(path).json()["publication"] == "draft"
    assert external.get(path, headers=bearer).json() == observer.get(path).json() == withdrawn
    assert [item["action"] for item in owner.get(path + "/history").json()] == [
        "reassessed", "withdrawn", "published", "reviewed", "assessed",
    ]
    assert owner.delete(PREFIX + "/integration/keys/" + key["key_id"]).status_code == 204
    assert external.get(path, headers=bearer).status_code == 401
    assert owner.get(PREFIX + "/integration/keys").json()[0]["status"] == "revoked"


def test_input_change_requires_fresh_review(fixture, session):
    owner, observer, _, project, _, event = fixture
    draft = assessment(owner, project, event).json()
    path = PREFIX + "/decisions/" + draft["decision_id"]
    assert owner.post(path + "/review", json=review_body(1)).status_code == 200
    project.dependencies[0].name = "新码头"
    session.commit()
    assert owner.get(path).json()["status"] == "needs_review"
    assert owner.post(path + "/publish", json={"revision": 2}).status_code == 409
    new = assessment(owner, project, event).json()
    assert new["revision"] == 3 and new["review"] is None and new["inputs"] != draft["inputs"]
    assert owner.post(path + "/review", json=review_body(3)).status_code == 200
    assert owner.post(path + "/publish", json={"revision": 4}).status_code == 200
    event.review_status = "rejected"
    session.commit()
    assert observer.get(path).json()["status"] == "needs_review"
    assert assessment(owner, project, event).status_code == 409


@pytest.mark.parametrize("flag", ["historical", "prospect"])
def test_no_confirmation_for_historical_or_prospect(fixture, session, flag):
    owner, _, _, project, _, event = fixture
    if flag == "prospect":
        project.status = "prospect"
    else:
        event.event_date = event.last_development_at = db.utcnow().date() - timedelta(days=365)
    session.commit()
    result = assessment(owner, project, event).json()
    assert result[flag]
    path = PREFIX + "/decisions/" + result["decision_id"]
    assert owner.post(path + "/review", json=review_body(1)).status_code == 422
    assert owner.post(path + "/review", json={"revision": 1, "outcome": "rejected", "note": "没有当前直接影响"}).status_code == 200


def test_samples_do_not_cross_application_boundary(fixture, session):
    owner, viewer, client, project, other, event = fixture
    event.data_status = "prototype_demo"
    other.data_status = "prototype_demo"
    session.commit()
    body = {"project_id": project.id, "label": "test"}
    assert owner.post(PREFIX + "/integration/keys", json=body | {"project_id": other.id}).status_code == 422
    key = owner.post(PREFIX + "/integration/keys", json=body).json()
    result = assessment(owner, project, event).json()
    assert result["sample"]
    path = PREFIX + "/decisions/" + result["decision_id"]
    assert owner.post(path + "/review", json=review_body(1)).status_code == 200
    assert owner.post(path + "/publish", json={"revision": 2}).status_code == 200
    assert viewer.get(path).json()["sample"]
    assert client.get(path, headers={"Authorization": "Bearer " + key["token"]}).status_code == 404
