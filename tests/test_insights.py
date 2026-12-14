from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from qianshao.api.app import create_app
from qianshao.models import Article, Event, Project, Source
from qianshao.rules import today
from qianshao.services import auth, insights

PASSWORD = "test-password-1"
TODAY = today()


def _event(session, title, country, kind="risk", severity="watch", industry="mining", days_ago=0, **kw):
    d = TODAY - timedelta(days=days_ago)
    ev = Event(title=title, kind=kind, country=country, countries=[country], industry=industry, severity=severity,
               event_date=d, last_development_at=d, **kw)
    session.add(ev)
    return ev


@pytest.fixture()
def world(session):
    session.add_all([
        Project(code="Z1", name="铜矿", country="ZMB", industry="mining"),
        Project(code="K1", name="茶园", country="KEN", industry="agriculture"),
        Source(name="Lusaka Times", url="https://lusakatimes.example/rss", country_hint="ZMB"),
    ])
    _event(session, "铜带省矿区抗议", "ZMB", severity="high", risk_tags=["labor_community"],
           locations=["Kitwe", "Zambia", "赞比亚"])
    _event(session, "赞比亚新矿业税", "ZMB", severity="medium", risk_tags=["policy"], days_ago=3)
    _event(session, "赞比亚旧闻", "ZMB", severity="high", days_ago=200)
    _event(session, "赞比亚上月停电", "ZMB", risk_tags=["supply_chain"], days_ago=40)
    _event(session, "肯尼亚港口罢工", "KEN", industry="infrastructure", risk_tags=["supply_chain"])
    tender = _event(session, "赞比亚矿权招标", "ZMB", kind="opportunity", opportunity_type="market", source_count=2)
    src = session.query(Source).one()
    session.flush()
    deadline = (TODAY + timedelta(days=12)).isoformat()
    session.add(Article(source_id=src.id, url="https://x.example/t", url_hash="t", domain="x.example", title="tender",
                        event_id=tender.id, labels={"opp_issuer": "ZCCM-IH", "opp_amount": "USD 40 million",
                                                    "opp_deadline": deadline, "opp_stage": "tendering"}))
    _event(session, "肯尼亚铁路融资", "KEN", kind="opportunity", industry="infrastructure", opportunity_type="finance")
    _event(session, "加纳农业补贴", "GHA", kind="opportunity", industry="agriculture", opportunity_type="policy_incentive")
    _event(session, "摩洛哥制造业园区", "MAR", kind="opportunity", industry="manufacturing", opportunity_type="market")
    session.commit()


@pytest.fixture()
def client(session):
    auth.create_user(session, "view1", PASSWORD, role="viewer")
    session.commit()
    c = TestClient(create_app(), headers={"X-QS": "1"})
    assert c.post("/api/auth/login", json={"username": "view1", "password": PASSWORD}).status_code == 200
    return c


def test_heat_levels():
    mk = lambda s: Event(severity=s)  # noqa: E731
    assert insights.heat([]) == {"score": 0, "level": "none"}
    assert insights.heat([mk("watch")])["level"] == "low"
    assert insights.heat([mk("high"), mk("watch")])["level"] == "medium"
    assert insights.heat([mk("high")] * 3)["level"] == "high"


def test_atlas_overview(world, client):
    data = client.get("/api/atlas?days=30&scope=all").json()
    rows = {r["country"]: r for r in data["countries"]}
    assert len(rows) == 54 and not rows["TCD"]["active"]  # 没动态的国家也列出来，排在最后
    zmb = rows["ZMB"]
    assert zmb["risk"] == 2 and zmb["opportunity"] == 1  # 200 天前的旧闻不算进 30 天
    assert zmb["risk_prev"] == 1  # 40 天前的停电算上一个 30 天
    assert zmb["heat"] == {"score": 5, "level": "medium"} and zmb["local_sources"] == 1 and zmb["projects"] == 1
    assert not zmb["coverage_gap"] and rows["KEN"]["coverage_gap"]  # 肯尼亚有项目但没有当地信源
    assert [r["country"] for r in data["countries"]][:2] == ["ZMB", "KEN"]  # 有项目的国家排前面
    assert rows["MAR"]["projects"] == 0 and data["totals"]["project_countries"] == 2
    assert data["totals"]["active"] == 4 and data["countries"][-1]["active"] is False
    assert client.get("/api/atlas?days=365").json()["countries"][0]["risk"] == 4


def test_atlas_country_detail(world, client):
    d = client.get("/api/atlas/zmb?days=30").json()
    assert d["name"] == "赞比亚" and d["totals"]["risk"] == 2 and d["totals"]["risk_prev"] == 1
    assert d["profile"]["capital"] == "卢萨卡" and d["profile"]["currency_code"] == "ZMW"
    assert "2 个风险事件" in d["summary"] and "1 个在管项目" in d["summary"]
    assert not d["comparable"] and "上一周期" not in d["summary"]  # 测试库里没有采集记录，上一周期不算采全
    assert d["opportunities"][0]["detail"]["issuer"] == "ZCCM-IH"
    assert len(d["series"]) == 30 and sum(b["risk"] for b in d["series"]) == 2
    assert d["risks"][0]["severity"] == "high"  # 严重的排前面
    assert d["projects"][0]["code"] == "Z1" and d["sources"][0]["name"] == "Lusaka Times"
    assert [name for name, _ in d["places"]] == ["基特韦"]  # 国家名不算热点地点
    assert len(client.get("/api/atlas/ZMB?days=90").json()["series"]) == 13
    assert len(client.get("/api/atlas/ZMB?days=365").json()["series"]) == 12
    assert client.get("/api/atlas/USA").status_code == 404


def test_radar_matching(world, client):
    data = client.get("/api/radar?days=30").json()
    by_title = {i["title"]: i["match"] for i in data["items"]}
    assert by_title["赞比亚矿权招标"]["level"] == "high" and by_title["赞比亚矿权招标"]["projects"] == ["Z1"]
    assert by_title["肯尼亚铁路融资"]["level"] == "medium"  # 同国不同行业
    assert by_title["加纳农业补贴"]["level"] == "medium"  # 同行业不同国
    assert by_title["摩洛哥制造业园区"]["level"] == "low"
    assert data["items"][0]["title"] == "赞比亚矿权招标"
    assert data["totals"] == {"all": 4, "shown": 4, "high": 1, "medium": 2, "countries": 4,
                              "open_deadlines": 1, "due_soon": 1, "with_amount": 1}
    detail = data["items"][0]["detail"]
    assert detail["amount"] == "USD 40 million" and detail["days_left"] == 12 and detail["stage"] == "tendering"
    assert client.get("/api/radar?days=30&stage=tendering").json()["totals"]["shown"] == 1
    mine = client.get("/api/radar?days=30&mine=true").json()
    assert mine["totals"]["shown"] == 3 and "摩洛哥制造业园区" not in [i["title"] for i in mine["items"]]
    assert client.get("/api/radar?days=30&type=finance").json()["items"][0]["title"] == "肯尼亚铁路融资"


def test_period_comparison_needs_full_history(world, client, session):
    art = session.query(Article).one()
    art.fetched_at = art.fetched_at - timedelta(days=100)  # 采集早于上一周期起点，才拿来比
    session.commit()
    d = client.get("/api/atlas/ZMB?days=30").json()
    assert d["comparable"] and "比上一周期增加 1 个" in d["summary"]
    assert client.get("/api/atlas?days=90").json()["comparable"] is False  # 90 天的上一周期要 180 天前就开始采


def test_radar_keyword_search(world, client):
    response = client.get("/api/radar", params={"days": 30, "q": "赞比亚 zccm"})
    assert response.status_code == 200
    data = response.json()
    assert [row["title"] for row in data["items"]] == ["赞比亚矿权招标"]
    assert data["totals"]["shown"] == 1
    assert data["totals"]["all"] == 4
    assert data["by_country"] == [["ZMB", 1]]
    assert client.get("/api/radar", params={"q": "zccm", "country": "KEN"}).json()["items"] == []
    assert len(client.get("/api/radar", params={"q": "   "}).json()["items"]) == 4


def test_radar_combined_fields_and_limits(world, client):
    for query in ("ZMB 矿业 ZCCM", "mining 赞比亚 zccm"):
        result = client.get("/api/radar", params={"q": query}).json()
        assert [row["title"] for row in result["items"]] == ["赞比亚矿权招标"]
    assert client.get("/api/radar", params={"q": "a" * 201}).status_code == 422
