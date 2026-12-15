"""世界银行采购公告：接口字段映射、授标解析、按公告编号合并、结构化字段不被打标改掉。"""

from datetime import date, timedelta

import httpx
import pytest
from sqlalchemy import select

from qianshao.models import Article, Event, FetchRun, Source
from qianshao.pipeline import runner
from qianshao.pipeline.cluster import assign
from qianshao.pipeline.fetchers import PoliteClient, fetch_worldbank, wb_award, wb_country, worldbank_item
from qianshao.pipeline.labeler import Labels, apply_preset
from qianshao.pipeline.runner import run_pipeline
from qianshao.rules import today
from qianshao.services import insights
from qianshao.services.relabel import relabel

SOON = (today() + timedelta(days=20)).isoformat()
NOTICE_DAY = today() - timedelta(days=3)


def _date(d: date) -> str:
    return d.strftime("%d-%b-%Y")


AWARD_HTML = """<div><h4>Contract Award</h4><p><b>Bid/Contract Reference No:</b>KE-KURA-1-CW-RFB</p></div>
<div class='row'><div class='col-sm-12'><u><b>Awarded Bidder(s):</b></u></div>
<div class='row col-sm-12'><b>CHINA ROAD AND BRIDGE CORPORATION (1064081)</b><br/>E-mail: bids@crbc.example<br/>Country: China<br/></br></div>
<div class='row col-sm-12'><b>NAIROBI WORKS LTD (1084620)</b><br/>Tel: +254 20 1234567<br/>Country: Kenya<br/></br></div>
<div class='col-sm-7'>Signed Contract price<br/>KES 1250000000.00</div></div>
<div class='row'><u><b>Evaluated Bidder(s):</b></u><b>SINO HYDRO (1064070)</b><br/>Country: China<br/>
Evaluated Bid Price<br/>KES 1300000000.00</div>"""


def notice(**kw) -> dict:
    base = {
        "id": "OP001", "notice_type": "Invitation for Bids", "noticedate": _date(NOTICE_DAY),
        "submission_deadline_date": f"{SOON}T00:00:00Z", "submission_deadline_time": "10:00",
        "project_ctry_name": "Kenya", "project_id": "P100", "project_name": "Kenya Urban Roads Program",
        "bid_reference_no": "KE-KURA-1-CW-RFB", "bid_description": "Construction of Thika Road Lot 1 in Nairobi",
        "procurement_group": "CW", "procurement_method_code": "RFB", "procurement_method_name": "Request for Bids",
        "contact_organization": "Kenya Urban Roads Authority", "contact_ctry_name": "Kenya",
        "notice_lang_name": "English",
        "notice_text": "<p>The Government of Kenya invites bids. Contact: Jane Doe, jane.doe@kura.go.ke, Tel: +254 20 7654321</p>",
    }
    return base | kw


def test_country_names_use_world_bank_spelling():
    assert wb_country("Congo, Democratic Republic of") == "COD"
    assert wb_country("Gambia, The") == "GMB"
    assert wb_country("Côte d'Ivoire") == "CIV" and wb_country("Cote d'Ivoire") == "CIV"
    assert wb_country("Niger") == "NER" and wb_country("Nigeria") == "NGA"
    assert wb_country("Eastern and Southern Africa") == "" and wb_country("Pakistan") == ""


def test_item_maps_structured_fields_and_drops_contacts():
    item = worldbank_item(notice())
    assert item.url.endswith("/procurement-detail/OP001")
    assert item.preset["countries"] == ["KEN"] and item.preset["opp_deadline"] == SOON
    assert item.preset["opp_stage"] == "tendering" and item.preset["opp_issuer"] == "Kenya Urban Roads Authority"
    assert item.preset["event_date"] == NOTICE_DAY.isoformat()
    assert item.preset["source_ref"] == "wb:KE-KURA-1-CW-RFB"
    assert "@" not in item.summary and "7654321" not in item.summary
    assert worldbank_item(notice(notice_type="General Procurement Notice")).preset["opp_stage"] == "announced"
    # 区域项目退回到联系机构所在国；非洲以外、个人咨询顾问不收
    regional = worldbank_item(notice(project_ctry_name="Eastern and Southern Africa", contact_ctry_name="Madagascar"))
    assert regional.preset["countries"] == ["MDG"]
    assert worldbank_item(notice(project_ctry_name="Pakistan", contact_ctry_name="Pakistan")) is None
    assert worldbank_item(notice(procurement_method_code="INDV")) is None
    past = (today() - timedelta(days=1)).isoformat()
    assert worldbank_item(notice(submission_deadline_date=f"{past}T00:00:00Z")) is None  # 已截止的招标不收


def test_award_parsing_counts_only_awarded_firms():
    award = wb_award(AWARD_HTML)
    assert [f["name"] for f in award["firms"]] == ["CHINA ROAD AND BRIDGE CORPORATION", "NAIROBI WORKS LTD"]
    assert award["amount"] == "KES 1,250,000,000"  # 评标价不算
    item = worldbank_item(notice(id="OP002", notice_type="Contract Award", notice_text=AWARD_HTML,
                                 submission_deadline_date=None))
    assert item.preset["opp_stage"] == "awarded" and item.preset["china_related"] is True
    assert "SINO HYDRO" not in item.preset["organizations"]
    assert "@" not in item.summary


def test_fetch_passes_query_params_and_filters_africa():
    seen = {}

    def handler(request: httpx.Request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        seen.update(request.url.params)
        data = {"total": "3", "procnotices": [notice(), notice(id="OP9", project_ctry_name="India", contact_ctry_name="India"),
                                              notice(id="OP8", procurement_method_code="INDV")]}
        return httpx.Response(200, json=data)

    src = Source(name="WB", kind="worldbank", url="https://search.worldbank.org/api/v2/procnotices",
                 query="notice_type_exact=Invitation for Bids^Request for Expression of Interest&rows=50")
    client = PoliteClient(transport=httpx.MockTransport(handler), sleep=lambda _: None, delay=0)
    items = fetch_worldbank(client, src)
    assert [i.url.rsplit("/", 1)[1] for i in items] == ["OP001"]
    assert seen["notice_type_exact"] == "Invitation for Bids^Request for Expression of Interest"
    assert seen["rows"] == "50" and seen["format"] == "json" and seen["srt"] == "submission_date"


def test_preset_overrides_labeler_output():
    llm = Labels(kind="risk", relevant=False, countries=["NGA"], primary_country="NGA", industry="transport",
                 risk_tags=["security"], severity="high", opp_deadline="2030-01-01", organizations=["KURA"],
                 title_zh="内罗毕锡卡路一标段施工招标", labeler="llm")
    preset = worldbank_item(notice()).preset | {"organizations": ["CRBC"], "china_related": True}
    out = apply_preset(llm, preset)
    assert out.kind == "opportunity" and out.relevant and out.countries == ["KEN"] and out.primary_country == "KEN"
    assert out.opp_deadline == SOON and out.opportunity_type == "market" and out.risk_tags == [] and out.severity == "watch"
    assert out.organizations == ["KURA", "CRBC"] and out.china_related
    assert out.title_zh == "内罗毕锡卡路一标段施工招标" and out.industry == "transport" and out.labeler == "llm"
    assert Labels.from_json(out.to_json()).preset == preset  # 存进库里，重标时还能再覆盖


@pytest.fixture()
def wb_source(session, monkeypatch):
    monkeypatch.setattr(runner, "llm_enabled", lambda _s: False)  # 不调用真实大模型
    src = Source(name="世界银行 · 采购公告（非洲）", kind="worldbank", url="https://search.worldbank.org/api/v2/procnotices",
                 credibility="official", fetch_full_text=False)
    session.add(src)
    session.commit()
    return src


def _client(notices):
    def handler(request: httpx.Request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        return httpx.Response(200, json={"total": str(len(notices)), "procnotices": notices})
    return PoliteClient(transport=httpx.MockTransport(handler), sleep=lambda _: None, delay=0)


def test_pipeline_records_same_url_changes_without_duplicates_or_new_project_alerts(session, wb_source):
    from qianshao.models import ProcurementRevision
    from qianshao.api.public import procurement_catalog
    raw = notice()
    first = runner.run_pipeline(source_ids=[wb_source.id], force=True, client=_client([raw]))
    assert session.get(FetchRun, first).new_articles == 1
    article = session.scalar(select(Article))
    original_id = article.id
    assert len(session.scalars(select(ProcurementRevision)).all()) == 1
    runner.run_pipeline(source_ids=[wb_source.id], force=True, client=_client([raw]))
    assert len(session.scalars(select(ProcurementRevision)).all()) == 1
    changed = raw | {'submission_deadline_date':str(today()+timedelta(days=40))+'T00:00:00Z'}
    run_id = runner.run_pipeline(source_ids=[wb_source.id], force=True, client=_client([changed]))
    session.expire_all()
    revisions = session.scalars(select(ProcurementRevision).order_by(ProcurementRevision.id)).all()
    assert len(revisions) == 2 and 'deadline' in revisions[-1].changed_fields
    assert session.scalar(select(Article)).id == original_id
    run = session.get(FetchRun, run_id)
    assert run.new_articles == 0 and run.new_events == 0 and run.new_alerts == 0
    assert procurement_catalog(session)['items'][0]['deadline'] == str(today()+timedelta(days=40))
    # An already-indexed notice can be shortened to an expired date; it must leave active results.
    expired = raw | {'submission_deadline_date':str(today()-timedelta(days=1))+'T00:00:00Z'}
    runner.run_pipeline(source_ids=[wb_source.id], force=True, client=_client([expired]))
    session.expire_all()
    assert procurement_catalog(session)['total'] == 0
    assert procurement_catalog(session,status='closed')['total'] == 1
    assert len(session.scalars(select(ProcurementRevision)).all()) == 3
    runner.run_pipeline(source_ids=[wb_source.id], force=True, client=_client([expired | {'id':'NEW-EXPIRED'}]))
    assert len(session.scalars(select(Article)).all()) == 1


def test_notice_noop_keeps_translation_and_time_only_edit_is_versioned(session, wb_source):
    from qianshao.models import ProcurementRevision
    raw = notice()
    runner.run_pipeline(source_ids=[wb_source.id],force=True,client=_client([raw]))
    article=session.scalar(select(Article))
    article.labels=article.labels | {'title_zh':'已完成的中文翻译'}
    article.labeler='llm';session.commit()
    fetched_at=article.fetched_at
    runner.run_pipeline(source_ids=[wb_source.id],force=True,client=_client([raw]))
    session.expire_all()
    assert article.labeler=='llm' and article.labels['title_zh']=='已完成的中文翻译'
    assert article.fetched_at==fetched_at
    assert len(session.scalars(select(ProcurementRevision)).all())==1
    runner.run_pipeline(source_ids=[wb_source.id],force=True,client=_client([raw | {'submission_deadline_time':'15:00'}]))
    session.expire_all()
    revisions=session.scalars(select(ProcurementRevision).order_by(ProcurementRevision.id)).all()
    assert revisions[-1].changed_fields==['deadline_details']
    assert revisions[-1].before['deadline_details'].endswith('10:00')
    assert revisions[-1].after['deadline_details'].endswith('15:00')


def test_human_notice_edits_are_not_overwritten_by_refetch(session, wb_source):
    from qianshao.models import ProcurementRevision
    raw=notice()
    runner.run_pipeline(source_ids=[wb_source.id],force=True,client=_client([raw]))
    article=session.scalar(select(Article));article.title='Human reviewed title';article.labeler='human';session.commit()
    runner.run_pipeline(source_ids=[wb_source.id],force=True,client=_client([raw | {'bid_description':'Changed upstream'}]))
    session.expire_all()
    assert article.title=='Human reviewed title'
    assert len(session.scalars(select(ProcurementRevision)).all())==1


def test_pipeline_merges_only_same_reference(session, wb_source):
    lot1 = notice()
    lot2 = notice(id="OP003", bid_reference_no="KE-KURA-2-CW-RFB", bid_description="Construction of Thika Road Lot 2 in Nairobi")
    award = notice(id="OP002", notice_type="Contract Award", notice_text=AWARD_HTML, submission_deadline_date=None,
                   noticedate=_date(date.today() - timedelta(days=1)))
    run_id = run_pipeline(force=True, client=_client([award, lot2, lot1]))
    session.expire_all()
    run = session.get(FetchRun, run_id)
    assert run.status == "ok", run.errors
    assert (run.new_articles, run.relevant, run.new_events) == (3, 3, 2)

    events = {ev.title: ev for ev in session.query(Event).all()}
    lot1_ev = next(ev for ev in events.values() if len(ev.articles) == 2)
    assert {a.url.rsplit("/", 1)[1] for a in lot1_ev.articles} == {"OP001", "OP002"}  # 招标 + 授标同号合并
    assert lot1_ev.kind == "opportunity" and lot1_ev.country == "KEN" and lot1_ev.china_related
    assert lot1_ev.evidence_level == "fact"  # 官方来源
    detail = insights.opportunity_detail(lot1_ev)
    assert detail["stage"] == "awarded" and detail["deadline"] == SOON and detail["amount"] == "KES 1,250,000,000"

    radar = insights.opportunity_radar(session, 30)
    assert radar["totals"]["all"] == 2 and radar["totals"]["open_deadlines"] == 2 and radar["totals"]["due_soon"] == 2

    # 重标（不调用大模型）后，国家、截止日期、阶段照旧，同号公告仍然只合并在一起
    relabel(use_llm=False)
    session.expire_all()
    evs = session.query(Event).filter(Event.kind == "opportunity").all()
    assert sorted(len(ev.articles) for ev in evs) == [1, 2]
    arts = session.query(Article).all()
    assert all(a.labels["opp_deadline"] == SOON or a.labels["opp_stage"] == "awarded" for a in arts)
    assert all(a.labels["countries"] == ["KEN"] and a.relevant for a in arts)

    # 再跑一次：接口返回同样的公告，不重复入库
    run_id2 = run_pipeline(force=True, client=_client([award, lot2, lot1]))
    session.expire_all()
    assert session.get(FetchRun, run_id2).new_articles == 0


def test_news_does_not_merge_into_procurement_event(session, wb_source):
    run_pipeline(force=True, client=_client([notice()]))
    session.expire_all()
    news = Labels(kind="opportunity", relevant=True, countries=["KEN"], primary_country="KEN", opportunity_type="market",
                  event_date=NOTICE_DAY, title_zh="肯尼亚锡卡路一标段施工招标")
    art = Article(url="https://news.example/thika", url_hash="x" * 40, title="Construction of Thika Road Lot 1 in Nairobi",
                  labels=news.to_json(), relevant=True)
    session.add(art)
    session.flush()
    event, change = assign(session, art, news, None)
    assert change == "created" and session.query(Event).count() == 2 and event.title == "肯尼亚锡卡路一标段施工招标"
