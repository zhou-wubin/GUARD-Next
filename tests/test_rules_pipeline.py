from datetime import date, datetime, timedelta

import httpx
import pytest

from qianshao.db import utcnow
from qianshao.models import Alert, Article, Dependency, Event, FetchRun, Follow, Project, Relation, Source
from qianshao.pipeline.alerts import alert_for_relation, alerts_for_follows
from qianshao.pipeline.cluster import assign
from qianshao.pipeline.fetchers import PoliteClient, url_hash
from qianshao.pipeline.labeler import rule_label
from qianshao.pipeline.matcher import match_event
from qianshao.pipeline.runner import run_pipeline
from qianshao.rules import freshness, upgrade_blockers
from qianshao.services.verification import UpgradeBlocked, verify

TODAY = utcnow().date()


def _article(session, source, url, title, body, published):
    art = Article(source_id=source.id, url=url, url_hash=url_hash(url), domain=httpx.URL(url).host,
                  title=title, content=body, published_at=published)
    session.add(art)
    session.flush()
    return art


def _source(session, name="A", credibility="mainstream"):
    s = Source(name=name, kind="rss", url=f"https://{name.lower()}.example/rss", credibility=credibility)
    session.add(s)
    session.flush()
    return s


# ---------------------------------------------------------------- 铁律
def test_upgrade_requires_relation_and_disruption_evidence():
    proximity_only = [{"kind": "proximity", "detail": "项目离事发地 5 公里"}]
    assert len(upgrade_blockers(proximity_only, {"detail": "停工"})) == 1
    assert len(upgrade_blockers([{"kind": "route", "detail": "车队经过受阻路段"}], None)) == 1
    assert upgrade_blockers([{"kind": "route", "detail": "车队经过受阻路段"}], {"detail": "两批货滞留"}) == []


def test_freshness_uses_latest_development():
    ev = Event(title="x", event_date=TODAY - timedelta(days=60), last_development_at=TODAY - timedelta(days=60))
    assert freshness(ev) == "history"
    ev.last_development_at = TODAY - timedelta(days=3)
    assert freshness(ev) == "current"


# ---------------------------------------------------------------- 聚类
def test_cross_source_clustering_and_old_news(session):
    a, b = _source(session, "A"), _source(session, "B")
    now = datetime.combine(TODAY, datetime.min.time())
    t1 = "Residents protest pollution at Chinese quarry in Naivasha"
    body1 = "Residents in Kedong, Naivasha protested dust and noise; NEMA issued a stop order."
    art1 = _article(session, a, "https://a.example/1", t1, body1, now)
    ev1, c1 = assign(session, art1, rule_label(t1, body1, now), a)
    assert c1 == "created" and ev1.evidence_level == "media_disclosure"

    t2 = "Naivasha quarry protest: NEMA halts Chinese-owned quarry in Kedong"
    body2 = "The quarry in Kedong, Naivasha was halted after residents protested pollution."
    art2 = _article(session, b, "https://b.example/2", t2, body2, now)
    ev2, c2 = assign(session, art2, rule_label(t2, body2, now), b)
    assert ev2.id == ev1.id and c2 == "mention"
    assert ev1.source_count == 2 and ev1.evidence_level == "fact"

    # 同一事件一周后又被转载：只增加报道数，不算新事态
    later = now + timedelta(days=5)
    t3 = "Naivasha residents still angry over Chinese quarry pollution in Kedong"
    body3 = f"On {TODAY.day} {TODAY.strftime('%B')} {TODAY.year} residents protested at the quarry in Kedong, Naivasha."
    art3 = _article(session, a, "https://a.example/3", t3, body3, later)
    ev3, c3 = assign(session, art3, rule_label(t3, body3, later), a)
    assert ev3.id == ev1.id and c3 == "mention"
    assert ev1.last_development_at == TODAY


def test_unrelated_events_same_country_not_merged(session):
    a = _source(session)
    now = datetime.combine(TODAY, datetime.min.time())
    t1, b1 = "Gunmen attack gold mine in Ituri", "Armed men attacked a gold mine in Djugu, Ituri."
    t2, b2 = "Ransomware hits Kinshasa port operator", "A cyber attack disrupted the port authority in Kinshasa."
    e1, _ = assign(session, _article(session, a, "https://a.example/x", t1, b1, now), rule_label(t1, b1, now), a)
    e2, _ = assign(session, _article(session, a, "https://a.example/y", t2, b2, now), rule_label(t2, b2, now), a)
    assert e1.id != e2.id


def _llm_labels(country, title_zh, orgs, kind="opportunity", opp="finance", tags=()):
    from qianshao.pipeline.labeler import Labels

    return Labels(kind=kind, relevant=True, countries=[country], primary_country=country, title_zh=title_zh,
                  organizations=list(orgs), opportunity_type=opp if kind == "opportunity" else "",
                  risk_tags=list(tags), event_date=TODAY, labeler="llm")


def test_cross_border_same_event_merges(session):
    """泛非事件：两家媒体各把主国家写成本国，标题高度相似 → 合并为一个事件。"""
    a, b = _source(session, "A"), _source(session, "B")
    now = datetime.combine(TODAY, datetime.min.time())
    art1 = _article(session, a, "https://a.example/aeb", "Afreximbank, APPO establish $5 billion Africa Energy Bank", "", now)
    ev1, _ = assign(session, art1, _llm_labels("NGA", "非洲进出口银行与APPO设立50亿美元非洲能源银行",
                                               ["Afreximbank", "APPO", "Africa Energy Bank"]), a)
    art2 = _article(session, b, "https://b.example/aeb", "African lenders formally establish $5 billion energy bank", "", now)
    ev2, change = assign(session, art2, _llm_labels("GHA", "非洲进出口银行与APPO正式设立非洲能源银行",
                                                    ["African Export-Import Bank", "Africa Energy Bank"]), b)
    assert ev2.id == ev1.id and change == "mention"
    assert set(ev1.countries) == {"NGA", "GHA"} and ev1.source_count == 2


def test_cross_border_lookalikes_stay_apart(session):
    a = _source(session)
    now = datetime.combine(TODAY, datetime.min.time())
    # 同类袭击发生在两个国家
    e1, _ = assign(session, _article(session, a, "https://a.example/n1", "Gunmen kill four in Plateau", "", now),
                   _llm_labels("NGA", "尼日利亚高原州枪手袭击致四人死亡", [], kind="risk", tags=["public_security"]), a)
    e2, _ = assign(session, _article(session, a, "https://a.example/b1", "Gunmen kill ten in Burkina", "", now),
                   _llm_labels("BFA", "布基纳法索枪手袭击致十人死亡", [], kind="risk", tags=["public_security"]), a)
    assert e1.id != e2.id
    # 同一机构在两国各做一件事
    e3, _ = assign(session, _article(session, a, "https://a.example/d1", "AfDB issues dirham bond", "", now),
                   _llm_labels("MAR", "非洲开发银行首次发行10亿摩洛哥迪拉姆债券", ["African Development Bank"]), a)
    e4, _ = assign(session, _article(session, a, "https://a.example/d2", "AfDB approves water loan", "", now),
                   _llm_labels("TZA", "非洲开发银行批准坦桑尼亚供水项目贷款", ["AfDB"]), a)
    assert e3.id != e4.id


def test_running_story_developments_stay_separate(session):
    """埃博拉这类跨国持续事态：不同进展不能因为都提到同一批国家、同一个疾控机构就合成一个事件。"""
    a = _source(session)
    now = datetime.combine(TODAY, datetime.min.time())
    saudi = _llm_labels("COD", "沙特因埃博拉疫情暂停公民赴肯尼亚并停发签证",
                        ["Saudi Press Agency", "Nigeria Centre for Disease Control and Prevention (NCDC)"],
                        kind="risk", tags=["public_security"])
    saudi.countries = ["COD", "KEN", "UGA", "NGA"]
    saudi.locations = ["Kenya", "Democratic Republic of the Congo", "Uganda", "North-east Nigeria"]
    e1, _ = assign(session, _article(session, a, "https://a.example/e1", "Saudi suspends travel to Kenya", "", now), saudi, a)

    nga = _llm_labels("NGA", "尼日利亚东北部发现两例埃博拉疑似病例，检测为阴性",
                      ["Nigeria Centre for Disease Control and Prevention (NCDC)"], kind="risk", tags=["public_security"])
    nga.locations = ["North-east Nigeria"]
    e2, _ = assign(session, _article(session, a, "https://a.example/e2", "Two suspected cases test negative", "", now), nga, a)
    assert e2.id != e1.id

    cod = _llm_labels("COD", "刚果（金）埃博拉疫情死亡超5000人", [], kind="risk", tags=["public_security"])
    cod.countries, cod.locations = ["COD", "KEN", "UGA"], ["Kenya", "Uganda"]
    e3, _ = assign(session, _article(session, a, "https://a.example/e3", "Ebola deaths top 5,000", "", now), cod, a)
    assert e3.id not in {e1.id, e2.id}


# ---------------------------------------------------------------- 匹配与告警
@pytest.fixture()
def projects(session):
    a1 = Project(code="A1", name="花卉", country="KEN", industry="agriculture", dependencies=[
        Dependency(kind="site", name="奈瓦沙种植基地", aliases=["Naivasha"]),
        Dependency(kind="airport", name="JKIA 冷链", aliases=["JKIA"], mechanism="aviation"),
    ])
    q1 = Project(code="Q1", name="采石", country="KEN", industry="mining",
                 dependencies=[Dependency(kind="site", name="Kedong 作业点", aliases=["Kedong"])])
    m9 = Project(code="M9", name="矿业", country="KEN", industry="mining")
    z1 = Project(code="Z1", name="赞比亚", country="ZMB", industry="mining")
    session.add_all([a1, q1, m9, z1])
    session.flush()
    return {p.code: p for p in (a1, q1, m9, z1)}


def _event(session, **kw):
    data = dict(title="奈瓦沙采石抗议", summary="Kedong, Naivasha 居民抗议", country="KEN", countries=["KEN"],
                industry="mining", risk_tags=["eco_compliance"], locations=["Naivasha", "Kedong"], severity="medium",
                event_date=TODAY, last_development_at=TODAY)
    ev = Event(**(data | kw))
    session.add(ev)
    session.flush()
    return ev


def test_matcher_tiers(session, projects):
    ev = _event(session)
    tiers = {rel.project.code: rel.tier for rel, _ in match_event(session, ev)}
    assert tiers == {"A1": "pending", "Q1": "pending", "M9": "indirect"}

    aviation = _event(session, title="南非空管勒索软件", summary="ATNS", country="ZAF", countries=["ZAF"],
                      industry="infrastructure", locations=[], mechanisms=["aviation"])
    tiers = {rel.project.code: rel.tier for rel, _ in match_event(session, aviation)}
    assert tiers == {"A1": "indirect"}

    # 道路、用水等属地机制不跨国：马拉维燃油短缺不该连到肯尼亚项目
    road = _event(session, title="马拉维燃油短缺", summary="Lilongwe", country="MWI", countries=["MWI"],
                  industry="energy", locations=["Lilongwe"], mechanisms=["road", "water"])
    projects["A1"].dependencies.append(Dependency(kind="water", name="湖区取水", mechanism="water"))
    session.flush()
    assert match_event(session, road) == []

    weak = _event(session, title="内罗毕抗议", summary="Nairobi", industry="other", locations=["Nairobi"])
    tiers = {rel.project.code: rel.tier for rel, _ in match_event(session, weak)}
    assert tiers == {"A1": "weak", "Q1": "weak", "M9": "weak"}


def test_auto_match_never_overrides_human_decision(session, projects):
    ev = _event(session)
    match_event(session, ev)
    rel = session.query(Relation).filter_by(project_id=projects["A1"].id).one()
    rel.tier, rel.reviewed_at = "indirect", utcnow()  # 人工降级
    assert match_event(session, ev) == []
    assert rel.tier == "indirect"


def test_verify_gate_and_strong_alert(session, projects):
    ev = _event(session)
    match_event(session, ev)
    rel = session.query(Relation).filter_by(project_id=projects["Q1"].id).one()
    with pytest.raises(UpgradeBlocked):
        verify(session, rel, [{"kind": "proximity", "detail": "相邻"}], {"detail": "停工"})
    assert rel.tier == "pending"
    alert = verify(session, rel, [{"kind": "location", "detail": "就是 Kedong 作业点"}], {"detail": "停工令生效"})
    assert rel.tier == "direct_verified" and alert.kind == "strong"


def test_history_events_produce_no_alerts(session, projects):
    old = TODAY - timedelta(days=400)
    ev = _event(session, event_date=old, last_development_at=old)
    session.add(Follow(target_type="country", target_value="KEN"))
    session.flush()
    for rel, _ in match_event(session, ev):
        assert alert_for_relation(session, rel) is None
    assert alerts_for_follows(session, ev) == []


def test_follow_alerts_merge_and_respect_major(session):
    ev = _event(session)
    session.add_all([Follow(target_type="country", target_value="KEN"),
                     Follow(target_type="risk_tag", target_value="eco_compliance"),
                     Follow(target_type="industry", target_value="mining", pref="major")])
    session.flush()
    alerts = alerts_for_follows(session, ev)
    assert len(alerts) == 1
    assert "肯尼亚" in alerts[0].body["hit"] and "生态合规" in alerts[0].body["hit"]
    assert "矿业" not in alerts[0].body["hit"]  # 仅重大，中风险不提醒
    assert alerts_for_follows(session, ev) == []  # 没有新事态不重复提醒


# ---------------------------------------------------------------- 重新打标
def test_relabel_rebuilds_live_events_but_keeps_human_work(session, projects):
    from qianshao.services.relabel import relabel

    src = _source(session)
    now = datetime.combine(TODAY, datetime.min.time())
    t1, b1 = "Residents protest pollution at Chinese quarry in Naivasha", "Kedong, Naivasha residents protested; NEMA acted."
    t2, b2 = "Gunmen attack gold mine in Ituri", "Armed men attacked a gold mine in Djugu, Ituri."
    e1, _ = assign(session, _article(session, src, "https://a.example/r1", t1, b1, now), rule_label(t1, b1, now), src)
    e2, _ = assign(session, _article(session, src, "https://a.example/r2", t2, b2, now), rule_label(t2, b2, now), src)
    e2.labels_locked = True  # 人工修正过标签
    session.commit()
    e1_id, e2_id = e1.id, e2.id

    plan = relabel(dry_run=True, use_llm=False)
    assert plan["articles"] == 1 and plan["events_rebuilt"] == 1

    result = relabel(use_llm=False)
    session.expire_all()
    assert result["events"] == 1 and session.get(Event, e2_id) is not None  # 锁定的事件保留
    assert session.get(Event, e1_id) is None  # 未保护的事件被重建
    rebuilt = session.query(Article).filter_by(url="https://a.example/r1").one().event
    assert rebuilt.country == "KEN"
    assert {r.project.code for r in rebuilt.relations} >= {"Q1", "A1"}


# ---------------------------------------------------------------- 端到端（模拟网络）
RSS = f"""<?xml version="1.0"?><rss version="2.0"><channel><title>t</title>
<item><title>Residents protest pollution at Chinese quarry in Naivasha</title><link>https://news.example/naivasha</link>
<description>Short teaser.</description><pubDate>{TODAY.strftime('%a, %d %b %Y')} 08:00:00 +0000</pubDate></item>
<item><title>Kenya wins athletics gold</title><link>https://news.example/sport</link>
<description>Celebrations in Nairobi.</description></item>
</channel></rss>"""
ARTICLE = """<html><head><title>Quarry protest</title></head><body><article><h1>Residents protest pollution at Chinese quarry in Naivasha</h1>
<p>More than 300 residents stormed a Chinese-owned quarry in Kedong, Naivasha on Tuesday, complaining that dust and
blasting noise were harming schools and homes. The National Environment Management Authority (NEMA) issued a stop order,
and a court granted an injunction halting operations while the case is heard. Residents vowed to continue protesting.</p>
<p>Local leaders said the quarry had been operating without a licence. The company did not respond to requests for comment.</p>
</article></body></html>"""


def test_pipeline_end_to_end(session, projects):
    session.add(Source(name="Mock", kind="rss", url="https://news.example/rss", credibility="local", country_hint="KEN"))
    session.add(Follow(target_type="country", target_value="KEN"))
    session.commit()
    calls = []

    def handler(request: httpx.Request):
        calls.append(str(request.url))
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        if request.url.path == "/rss":
            return httpx.Response(200, text=RSS, headers={"content-type": "application/rss+xml"})
        if request.url.path == "/naivasha":
            return httpx.Response(200, text=ARTICLE, headers={"content-type": "text/html"})
        return httpx.Response(404)

    client = PoliteClient(transport=httpx.MockTransport(handler), sleep=lambda _: None, delay=0)
    run_id = run_pipeline(force=True, client=client)
    session.expire_all()
    run = session.get(FetchRun, run_id)
    assert run.status == "ok", run.errors
    assert (run.fetched, run.new_articles, run.relevant, run.new_events) == (2, 2, 1, 1)
    assert "https://news.example/sport" not in calls  # 不相关的文章不抓原文
    ev = session.query(Event).one()
    assert ev.country == "KEN" and ev.industry == "mining"
    tiers = {r.project.code: r.tier for r in ev.relations}
    assert tiers["Q1"] == "pending" and tiers["A1"] == "pending"
    kinds = sorted(a.kind for a in session.query(Alert).all())
    assert kinds.count("watch") == 3 and "strong" not in kinds and "weak" in kinds

    # 再跑一次：没有新文章，不产生新告警
    run_id2 = run_pipeline(force=True, client=client)
    session.expire_all()
    run2 = session.get(FetchRun, run_id2)
    assert run2.new_articles == 0 and run2.new_alerts == 0
