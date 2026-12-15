from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, text

from qianshao import db
from qianshao.api.app import create_app
from qianshao.api.public import public_link
from qianshao.models import Article, Source
from qianshao.pipeline.fetchers import url_hash
from qianshao.services import auth


def article(source, title, url, **changes):
    return Article(source_id=source.id, title=title, url=url, url_hash=url_hash(url),
                   **({"relevant": True, "fetched_at": db.utcnow(), "labels": {}} | changes))


def test_anonymous_home_is_public_and_private_apis_stay_protected(session):
    app = create_app()
    guest = TestClient(app, follow_redirects=False)
    for path in ("/", "/index.html", "/about"):
        response = guest.get(path)
        assert response.status_code == 200 and "公开动态" in response.text
        assert "/assets/public.js" in response.text
    assert guest.get("/").headers["vary"] == "Cookie"
    assert guest.get("/api/projects").status_code == 401
    assert guest.get("/api/admin/settings/llm").status_code == 401
    assert guest.get("/api/public/news").json()["items"] == []
    assert guest.get("/admin/").status_code == 302
    assert guest.get("/docs").status_code == 302
    auth.create_user(session, "public-test", "temporary-test-password", role="analyst")
    session.commit()
    guest.headers["X-QS"] = "1"
    assert guest.post("/api/auth/login", json={"username": "public-test", "password": "temporary-test-password"}).is_success
    assert "/assets/public.js" in guest.get("/").text
    assert "/assets/app.js" in guest.get("/team").text
    assert guest.get("/login").headers["location"] == "/team"
    assert guest.get("/admin/").status_code == 302
    assert "/assets/public.js" in guest.get("/about").text


def test_public_feed_requires_opt_in_and_projects_never_appear(session):
    public = Source(name="Public Ghana", url="https://www.myjoyonline.com/feed/", country_hint="GHA", public_listing=True)
    private = Source(name="INTERNAL_SOURCE", url="https://example.org/private.xml")
    disabled = Source(name="DISABLED_SOURCE", url="https://example.org/old.xml", public_listing=True, enabled=False)
    html = Source(name="INTERNAL_HTML", kind="html", url="https://example.org/list", public_listing=True)
    session.add_all([public, private, disabled, html])
    session.flush()
    session.add(article(public, "Ghana announces investment policy", "https://www.myjoyonline.com/new-policy/",
                        content="PRIVATE_FULL_TEXT", summary="PRIVATE_SUMMARY", labeler="llm",
                        labels={"primary_country": "GHA", "title_zh": "加纳公布投资政策", "project_note": "PRIVATE_PROJECT"}))
    for source in (private, disabled, html):
        session.add(article(source, "PRIVATE_ARTICLE", f"https://example.org/{source.id}"))
    session.add(article(public, "OLD_ARTICLE", "https://example.org/old", published_at=db.utcnow()-timedelta(days=60)))
    session.add(article(public, "IRRELEVANT_ARTICLE", "https://example.org/sport", relevant=False))
    session.add(article(public, "UNSAFE_URL", "http://127.0.0.1/admin"))
    session.commit()
    response = TestClient(create_app()).get("/api/public/news")
    data = response.json()
    assert response.status_code == 200 and data["source_count"] == 1
    assert data["countries"] == [{"code": "GHA", "name": "加纳"}]
    assert len(data["items"]) == 1 and data["items"][0]["title"] == "加纳公布投资政策"
    assert set(data["items"][0]) == {"title", "original_title", "url", "source", "country", "country_name", "published_at", "fetched_at"}
    assert "PRIVATE_" not in response.text and "INTERNAL_" not in response.text
    assert "OLD_ARTICLE" not in response.text and "IRRELEVANT_ARTICLE" not in response.text
    public.public_listing = False
    session.commit()
    assert TestClient(create_app()).get("/api/public/news").json()["items"] == []


@pytest.mark.parametrize("url", ["javascript:alert(1)", "http://127.0.0.1/", "http://127.1/", "http://0x7f.0.0.1/", "http://10.1.1.1/", "http://[::1]/",
                                 "https://localhost/", "https://service.internal/", "https://name:password@example.org/",
                                 "https://example.org/?api_key=private", "https://example.org/?token=private"])
def test_public_links_do_not_publish_credentials_or_local_addresses(url):
    assert public_link(url) is None


def test_public_feed_has_bounded_limit_and_utc_timestamps(session):
    source = Source(name="Public", url="https://example.org/rss", public_listing=True)
    session.add(source)
    session.flush()
    for i in range(5):
        session.add(article(source, f"News {i}", f"https://example.org/news/{i}"))
    session.commit()
    client = TestClient(create_app())
    result = client.get("/api/public/news?limit=2").json()
    assert len(result["items"]) == 2 and result["updated_at"].endswith("Z")
    assert client.get("/api/public/news?limit=1000").status_code == 422
    assert client.get("/api/public/news?limit=0").status_code == 422


def test_legacy_sources_stay_private_after_idempotent_upgrade():
    with db.engine.begin() as connection:
        connection.execute(text("DROP TABLE sources"))
        connection.execute(text("CREATE TABLE sources (id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO sources (id) VALUES (1)"))
    db.init_db()
    db.init_db()
    assert "public_listing" in {column["name"] for column in inspect(db.engine).get_columns("sources")}
    with db.engine.connect() as connection:
        assert connection.execute(text("SELECT public_listing FROM sources WHERE id=1")).scalar() == 0
