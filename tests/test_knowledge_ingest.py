from datetime import date

from qianshao.models import KnowledgeClause
from qianshao.seed_knowledge import seed
from qianshao.services import knowledge, knowledge_ingest


HTML = """<html><body>
<h1>肯尼亚投资指南（测试样例）</h1>
<p>一、公司注册</p>
<p>在肯尼亚设立公司须在商业登记处办理名称预留与注册，外资可独资。注册完成后向税务局申请税号。</p>
<p>二、税务</p>
<p>增值税标准税率为 16%，登记门槛为连续 12 个月应税供应 500 万肯尼亚先令。企业所得税税率为 30%。</p>
<p>三、用工</p>
<p>雇员连续服务满 12 个月享有至少 21 个工作日带薪年假。最低工资按行业与地区分别公布。</p>
</body></html>"""


def test_split_sections_keeps_pages_and_topics():
    pages = ["封面\n目录", "一、公司注册\n在肯尼亚设立公司须在商业登记处办理注册，外资可以独资。\n"
             "二、增值税\n增值税标准税率为 16%，登记门槛为 500 万肯尼亚先令。"]
    rows = knowledge_ingest.extract_sections(pages)
    assert rows, "样本应切出至少一段"
    assert all(row["page_from"] >= 1 and row["page_to"] >= row["page_from"] for row in rows)
    assert all(row["chars"] >= knowledge_ingest.MIN_SECTION for row in rows)
    topics = {row["topic"] for row in rows}
    assert topics <= set(knowledge_ingest.TOPIC_KEYWORDS)
    assert "tax" in topics or "law" in topics


def test_ingest_html_and_retrieve_with_page_citation(session, tmp_path, monkeypatch):
    monkeypatch.setattr(knowledge_ingest, "DATA_DIR", tmp_path / "knowledge")
    source = tmp_path / "kenya-guide.html"
    source.write_text(HTML, encoding="utf-8")
    result = knowledge_ingest.ingest(
        session, str(source), country="KEN", kind="guide", title="肯尼亚投资指南（测试样例）",
        authority="商务部", url="https://example.gov.cn/kenya", version="2025 年版",
        published_on=date(2025, 9, 1),
    )
    session.commit()
    assert result["status"] == "parsed"
    assert result["sections"] >= 2
    assert (tmp_path / "knowledge").exists()

    again = knowledge_ingest.ingest(session, str(source), country="KEN", kind="guide")
    assert again["status"] == "skipped", "同一份文件第二次导入应跳过"

    answer = knowledge.answer(session, question="肯尼亚增值税登记门槛是多少", country="KEN", topic="tax",
                              as_of=date(2026, 11, 14), use_model=False, web_query="")
    evidence = answer["evidence"]
    assert evidence, "导入的段落应能作为依据被检索到"
    first = evidence[0]
    assert first["origin"] == "document"
    assert first["source_type"] == "secondary"
    assert "页" in first["reference"]
    assert "16%" in first["body"] or "500 万" in first["body"]

    matrix = knowledge_ingest.coverage(session, [("KEN", "肯尼亚")])
    cell = matrix["cells"]["KEN"]["cells"]["tax"]
    assert cell["sections"] >= 1
    assert matrix["cells"]["KEN"]["documents"] == 1


def test_manual_cards_still_win_over_documents(session, tmp_path, monkeypatch):
    """人工整理过的条目排在原文段落前面，避免被二手指南稀释。"""
    monkeypatch.setattr(knowledge_ingest, "DATA_DIR", tmp_path / "knowledge")
    seed()
    source = tmp_path / "ghana.html"
    source.write_text("<p>增值税税率 15%，登记门槛 750000 加纳塞地。增值税改革自 2026 年起施行。</p>", encoding="utf-8")
    knowledge_ingest.ingest(session, str(source), country="GHA", kind="guide", title="加纳测试指南")
    session.add(KnowledgeClause(country="GHA", topic="tax", title="加纳 VAT 手册条目", authority="Ghana Revenue Authority",
                                reference="VAT 改革公告", url="https://gra.gov.gh/", body="增值税登记门槛 750000 加纳塞地",
                                source_type="official", effective_from=date(2026, 1, 1)))
    session.commit()
    answer = knowledge.answer(session, question="加纳增值税登记门槛", country="GHA", topic="tax",
                              as_of=date(2026, 11, 14), use_model=False, web_query="")
    origins = [row["origin"] for row in answer["evidence"]]
    assert origins[0] == "knowledge"
    assert "document" in origins


def test_overview_reports_coverage_matrix(session):
    from fastapi.testclient import TestClient

    from qianshao.api.app import create_app
    from qianshao.models import KnowledgeDocument, KnowledgeSection
    from qianshao.services import auth

    auth.create_user(session, "admin-kb", "temporary-password", role="admin")
    auth.create_user(session, "viewer-kb", "temporary-password", role="viewer")
    document = KnowledgeDocument(country="KEN", title="测试用工指南", authority="测试机构", kind="guide",
                                 sha256="a" * 64, pages=8, sections=1, language="zh")
    session.add(document)
    session.flush()
    session.add(KnowledgeSection(document_id=document.id, country="KEN", topic="labor", heading="劳动合同",
                                 body="劳动合同与解雇补偿的规定。", chars=15, page_from=3, page_to=3))
    session.commit()

    client = TestClient(create_app(), headers={"X-QS": "1"})
    assert client.get("/api/admin/knowledge/overview").status_code == 401
    assert client.post("/api/auth/login", json={"username": "viewer-kb", "password": "temporary-password"}).is_success
    assert client.get("/api/admin/knowledge/overview").status_code == 403

    assert client.post("/api/auth/login", json={"username": "admin-kb", "password": "temporary-password"}).is_success
    data = client.get("/api/admin/knowledge/overview").json()
    assert data["totals"]["documents"] == 1
    assert data["documents"][0]["title"] == "测试用工指南"
    assert data["coverage"]["cells"]["KEN"]["cells"]["labor"]["sections"] == 1
    assert data["coverage"]["cells"]["KEN"]["cells"]["tax"]["sections"] == 0
    assert len(data["coverage"]["countries"]) == 12


def test_chinese_question_finds_english_statute(session, tmp_path, monkeypatch):
    """中文提问要能命中英文原文：靠术语表扩展 + 概念过滤。"""
    monkeypatch.setattr(knowledge_ingest, "DATA_DIR", tmp_path / "knowledge")
    source = tmp_path / "employment-code.md"
    source.write_text(
        "### Section 55 — Termination by redundancy\n"
        "An employer may terminate a contract of employment by reason of redundancy. "
        "Where the contract of employment is terminated, severance pay and compensation for the employee "
        "shall be at the rate of not less than twenty-five percent of the employee's wages.\n",
        encoding="utf-8",
    )
    result = knowledge_ingest.ingest(session, str(source), country="ZMB", kind="statute",
                                     title="Employment Code Act", authority="LawCodex", language="en")
    session.commit()
    assert result["status"] == "parsed"
    assert result["topics"].get("labor", 0) >= 1

    answer = knowledge.answer(session, question="解雇补偿是多少？", country="ZMB", topic="labor",
                              as_of=date(2026, 11, 14), use_model=False, web_query="")
    assert answer["evidence"], "中文问题应命中英文法条"
    assert any(row["origin"] == "document" and "severance" in row["body"].lower() for row in answer["evidence"])
