"""重点范围：12 个重点国 × 6 大优势产业。"""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from qianshao import focus
from qianshao.api.app import create_app
from qianshao.models import Event
from qianshao.pipeline.labeler import LLM_SCHEMA, rule_label
from qianshao.rules import today
from qianshao.services import auth, insights

PASSWORD = "test-password-1"


def _event(session, title, country, kind="risk", industry="other", segment="", subtypes=(), **kw):
    d = today() - timedelta(days=kw.pop("days_ago", 0))
    ev = Event(title=title, kind=kind, country=country, countries=[country], industry=industry, segment=segment,
               subtypes=list(subtypes), severity="watch", event_date=d, last_development_at=d, **kw)
    session.add(ev)
    return ev


@pytest.mark.parametrize("industry,segment,subtypes,expected", [
    ("mining", "extraction", ["copper"], "mining"),
    ("automotive", "", [], "automotive"),
    ("medical_devices", "", [], "medical_devices"),
    ("construction_machinery", "", [], "construction_machinery"),
    ("agriculture", "planting", ["cocoa"], "modern_agriculture"),
    ("energy", "renewables", [], "green_energy"),
    ("energy", "power", ["hydro"], "green_energy"),
    ("energy", "oil_gas", ["oil_gas"], ""),  # 油气不算绿色能源
    ("infrastructure", "transport", [], ""),
    ("other", "", [], ""),
])
def test_focus_industry(industry, segment, subtypes, expected):
    assert focus.focus_industry(industry, segment, subtypes) == expected


@pytest.mark.parametrize("title,industry", [
    ("Sany delivers 120 excavators and wheel loaders to Zambian copper mine", "construction_machinery"),
    ("Toyota opens vehicle assembly plant in Kenya, plans electric vehicles", "automotive"),
    ("Ghana health ministry tenders medical equipment and diagnostic kits for 50 hospitals", "medical_devices"),
    ("Hybrid rice seeds from Hunan boost yields in Madagascar", "agriculture"),
])
def test_rule_label_new_industries(title, industry):
    assert rule_label(title, "").industry == industry


def test_vehicle_attack_is_not_automotive():
    # 「车辆遇袭」不能因为出现 vehicle 就标成汽车产业
    assert rule_label("Gunmen ambush vehicle on highway in northern Nigeria", "").industry != "automotive"


def test_llm_schema_has_new_industries():
    enum = LLM_SCHEMA["properties"]["industry"]["enum"]
    assert {"automotive", "medical_devices", "construction_machinery"} <= set(enum)
    assert {"solar", "hydro", "rice", "cocoa"} <= set(LLM_SCHEMA["properties"]["subtypes"]["items"]["enum"])


def test_focus_scope_constants():
    assert len(focus.FOCUS_COUNTRIES) == 12 and len(focus.FOCUS_INDUSTRIES) == 6
    assert focus.meta()["units"] == 72


@pytest.fixture()
def world(session):
    _event(session, "赞比亚矿区抗议", "ZMB", industry="mining")
    _event(session, "安哥拉光伏电站并网", "AGO", kind="opportunity", industry="energy", segment="renewables",
           opportunity_type="project_pipeline")
    _event(session, "肯尼亚埃博拉疫情", "KEN")
    _event(session, "肯尼亚卫生部采购医疗设备", "KEN", kind="opportunity", industry="medical_devices",
           opportunity_type="market")
    _event(session, "乍得边境冲突", "TCD")  # 非重点国
    _event(session, "埃塞俄比亚工业园招商", "ETH", kind="opportunity", industry="manufacturing",
           opportunity_type="policy_incentive")  # 非重点国
    session.commit()


def test_overview_defaults_to_all_countries(session, world):
    data = insights.country_overview(session, 30, scope="focus")
    assert data["scope"] == "focus" and data["focus_total"] == 12
    assert {r["country"] for r in data["countries"]} == set(focus.FOCUS_COUNTRIES)
    assert data["totals"]["risk"] == 2 and data["totals"]["opportunity"] == 2  # 乍得、埃塞的事件不算
    everything = insights.country_overview(session, 30)
    assert everything["scope"] == "all" and len(everything["countries"]) == 54 and everything["totals"]["risk"] == 3
    assert {r["country"]: r["focus"] for r in everything["countries"]}["TCD"] is False


def test_radar_scope(session, world):
    titles = lambda d: {ev.title for ev, _, _ in d["items"]}  # noqa: E731
    assert "埃塞俄比亚工业园招商" in titles(insights.opportunity_radar(session, 30))
    assert "埃塞俄比亚工业园招商" not in titles(insights.opportunity_radar(session, 30, scope="focus"))
    # 指定了非重点国时按国家筛，不受重点范围限制
    assert titles(insights.opportunity_radar(session, 30, country="ETH")) == {"埃塞俄比亚工业园招商"}


def test_country_detail_focus_industries(session, world):
    d = insights.country_detail(session, "KEN", 30)
    rows = {r["key"]: r for r in d["focus_industries"]}
    assert list(rows) == list(focus.FOCUS_INDUSTRIES)  # 6 行固定列出
    assert rows["medical_devices"]["opportunity"] == 1 and rows["mining"]["risk"] == 0
    assert d["other_industries"] == [("other", 1)] and d["focus"] is True


def test_api_meta_and_scope(session, world):
    auth.create_user(session, "view1", PASSWORD, role="viewer")
    session.commit()
    c = TestClient(create_app(), headers={"X-QS": "1"})
    assert c.post("/api/auth/login", json={"username": "view1", "password": PASSWORD}).status_code == 200
    meta = c.get("/api/meta").json()
    assert len(meta["focus"]["countries"]) == 12 and meta["focus"]["industries"]["green_energy"] == "绿色能源"
    assert len(c.get("/api/atlas").json()["countries"]) == 54
    assert len(c.get("/api/atlas?scope=focus").json()["countries"]) == 12
    items = c.get("/api/radar?days=30").json()["items"]
    assert {i["country"] for i in items} == {"AGO", "ETH", "KEN"}
    assert {i["focus_industry"] for i in items if i["country"] != "ETH"} == {"green_energy", "medical_devices"}
