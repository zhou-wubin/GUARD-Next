from datetime import date

from qianshao.models import KnowledgeDocument, KnowledgeSection
from qianshao.services import retrieval


def _doc(session, country="KEN", title="测试法条"):
    document = KnowledgeDocument(country=country, title=title, authority="测试", kind="statute",
                                 sha256=f"{title}-{country}", pages=1, sections=0, language="en")
    session.add(document)
    session.flush()
    return document


def test_pick_terms_keeps_short_words_for_recall():
    """只挑长词会让中文短语筛不出候选，短词必须保留。"""
    words = {"增值税登记门槛", "增值税", "登记", "门槛", "value added tax", "vat"}
    picked = retrieval.pick_terms(words)
    assert "增值税" in picked and "登记" in picked
    assert len(picked) <= retrieval.MAX_TERMS


def test_bm25_prefers_rare_term_over_common_one(session):
    document = _doc(session)
    common = "wage " * 60 + "the worker receives a wage and other remuneration. " * 5
    precise = "overtime is paid at one and a half times the wage for hours worked beyond normal hours."
    session.add_all([
        KnowledgeSection(document_id=document.id, country="KEN", topic="labor", heading="wages",
                         body=common, chars=len(common), page_from=1, page_to=1),
        KnowledgeSection(document_id=document.id, country="KEN", topic="labor", heading="overtime",
                         body=precise, chars=len(precise), page_from=2, page_to=2),
    ])
    session.commit()

    hits = retrieval.search(session, country="KEN", topic="labor", terms={"overtime", "wage"}, limit=2)
    assert hits, "应至少命中一段"
    assert "overtime" in hits[0].section.body.lower(), "含罕见词的段落应排在前面"


def test_as_of_filters_future_documents(session):
    document = _doc(session, country="GHA", title="2025 年资料")
    document.published_on = date(2025, 6, 30)
    session.add(document)
    session.flush()
    session.add(KnowledgeSection(document_id=document.id, country="GHA", topic="tax", heading="增值税",
                                 body="增值税税率 15%，登记门槛 75 万塞地。", chars=30, page_from=1, page_to=1))
    session.commit()

    old = retrieval.search(session, country="GHA", topic="tax", terms={"增值税"}, as_of=date(2024, 1, 1))
    new = retrieval.search(session, country="GHA", topic="tax", terms={"增值税"}, as_of=date(2026, 1, 1))
    assert old == [], "早于发布日的提问不应命中"
    assert len(new) == 1


def test_search_is_scoped_to_country_and_topic(session):
    document = _doc(session, country="ZMB")
    session.add(document)
    session.flush()
    session.add(KnowledgeSection(document_id=document.id, country="ZMB", topic="labor", heading="",
                                 body="severance pay at twenty-five percent of wages", chars=48, page_from=1, page_to=1))
    session.commit()

    assert retrieval.search(session, country="ZMB", topic="labor", terms={"severance", "wage"})
    assert retrieval.search(session, country="ZMB", topic="tax", terms={"severance", "wage"}) == []
    assert retrieval.search(session, country="KEN", topic="labor", terms={"severance", "wage"}) == []
