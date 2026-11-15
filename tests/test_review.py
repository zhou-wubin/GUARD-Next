from datetime import date, datetime, timedelta

from qianshao.models import KnowledgeDocument
from qianshao.services import review


def _doc(session, published=None, country="KEN", title="测试资料"):
    document = KnowledgeDocument(country=country, title=title, authority="测试", kind="guide",
                                 sha256=f"{title}{country}{published}", pages=1, sections=0,
                                 published_on=published)
    session.add(document)
    session.flush()
    return document


def test_state_covers_four_cases():
    today = date(2026, 11, 14)
    document = KnowledgeDocument(country="KEN", title="x", authority="y", kind="guide", sha256="a" * 64)
    assert review.state(document, None, today)["status"] == "unplanned", "没有发布日也没有复核记录"

    document.published_on = date(2026, 9, 1)  # +365 = 2027-09-01
    assert review.state(document, None, today)["status"] == "ok"

    document.published_on = date(2025, 12, 1)  # +365 = 2026-12-01，13 天后到期
    assert review.state(document, None, today)["status"] == "due_soon"

    document.published_on = date(2024, 1, 1)
    assert review.state(document, None, today)["status"] == "overdue"


def test_review_record_overrides_interval(session):
    today = date(2026, 11, 14)
    document = _doc(session, published=date(2024, 1, 1))
    session.commit()
    assert review.rows(session, today=today)[0]["status"] == "overdue"

    review.record(session, document.id, user="analyst", next_review_at=date(2027, 5, 1), note="核对过")
    session.commit()
    row = review.rows(session, today=today)[0]
    assert row["status"] == "ok"
    assert row["due"] == "2027-05-01"
    assert row["reviewed_by"] == "analyst"
    assert row["note"] == "核对过"


def test_summary_counts(session):
    today = date(2026, 11, 14)
    _doc(session, published=date(2024, 1, 1), title="过期")
    _doc(session, published=date(2025, 12, 1), title="快到期")
    _doc(session, published=date(2026, 9, 1), title="有效")
    _doc(session, published=None, title="未安排")
    session.commit()
    summary = review.summary(session, today=today)
    assert summary["counts"] == {"ok": 1, "due_soon": 1, "overdue": 1, "unplanned": 1}


def test_api_requires_admin_and_records(session):
    from fastapi.testclient import TestClient

    from qianshao.api.app import create_app
    from qianshao.services import auth

    document = _doc(session, published=date(2023, 1, 1), title="过期资料")
    auth.create_user(session, "kb-admin", "temporary-password", role="admin")
    auth.create_user(session, "kb-viewer", "temporary-password", role="viewer")
    session.commit()

    client = TestClient(create_app(), headers={"X-QS": "1"})
    assert client.get("/api/admin/knowledge/reviews").status_code == 401
    assert client.post("/api/auth/login", json={"username": "kb-viewer", "password": "temporary-password"}).is_success
    assert client.get("/api/admin/knowledge/reviews").status_code == 403

    assert client.post("/api/auth/login", json={"username": "kb-admin", "password": "temporary-password"}).is_success
    data = client.get("/api/admin/knowledge/reviews").json()
    assert data["summary"]["counts"]["overdue"] >= 1
    assert any(row["title"] == "过期资料" for row in data["items"])

    future = (datetime.now().date() + timedelta(days=200)).isoformat()
    response = client.post(f"/api/admin/knowledge/{document.id}/review",
                           json={"next_review_at": future, "note": "已核对"})
    assert response.status_code == 200

    updated = client.get("/api/admin/knowledge/reviews").json()
    item = next(row for row in updated["items"] if row["title"] == "过期资料")
    assert item["status"] == "ok" and item["due"] == future
