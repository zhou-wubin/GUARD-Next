import pytest

from qianshao.models import KnowledgeDocument, KnowledgeSection
from qianshao.services import embeddings, retrieval


class FakeEmbedder:
    """用词频造三维向量，够验证存取与排序，不依赖真模型。"""

    provider = "local"
    model = "fake"
    dim = 3

    def embed(self, texts):
        vectors = []
        for text in texts:
            lowered = text.lower()
            vectors.append(embeddings.normalize([
                lowered.count("解雇") + lowered.count("severance"),
                lowered.count("税") + lowered.count("tax"),
                lowered.count("海关") + lowered.count("customs"),
            ]) if any(lowered.count(word) for word in ("解雇", "severance", "税", "tax", "海关", "customs")) else [0.0, 0.0, 0.0])
        return vectors


@pytest.fixture()
def corpus(session):
    document = KnowledgeDocument(country="ZMB", title="测试法规", authority="测试", kind="statute",
                                 sha256="z" * 64, pages=1, sections=0, language="zh")
    session.add(document)
    session.flush()
    rows = {
        "labor": "解雇员工应付补偿，severance pay 不低于 25% 工资。",
        "tax": "企业所得税税率 30%，增值税 16%。",
        "customs": "海关报关需要提单，customs clearance。",
    }
    sections = {}
    for topic, body in rows.items():
        section = KnowledgeSection(document_id=document.id, country="ZMB", topic=topic, heading=topic,
                                   body=body, chars=len(body), page_from=1, page_to=1)
        session.add(section)
        session.flush()
        sections[topic] = section
    session.commit()
    return sections


def test_build_stores_vectors_and_skips_existing(session, corpus):
    pytest.importorskip("numpy")
    written = embeddings.build(session, FakeEmbedder())
    session.commit()
    assert written == 3
    assert embeddings.count(session, "local", "fake") == 3
    assert embeddings.build(session, FakeEmbedder()) == 0, "已有向量不应重复写入"


def test_vector_search_returns_closest_section(session, corpus, monkeypatch):
    pytest.importorskip("numpy")
    embeddings.build(session, FakeEmbedder())
    session.commit()
    monkeypatch.setattr(embeddings, "get", lambda cfg: FakeEmbedder())
    cfg = {"embedding_provider": "local", "embedding_model": "fake"}
    hits = embeddings.search(session, cfg=cfg, country="ZMB", topic="labor", question="解雇补偿怎么算", limit=3)
    assert hits
    assert hits[0][0] == corpus["labor"].id


def test_hybrid_uses_vector_hits_beyond_bm25(session, corpus, monkeypatch):
    """BM25 召回不到、但语义相近的段落，混合检索要能带出来。"""
    monkeypatch.setattr(embeddings, "search", lambda *a, **k: [(corpus["customs"].id, 0.9)])
    hits, mode = retrieval.hybrid(session, country="ZMB", topic="labor", terms={"解雇"},
                                  question="清关", limit=5, cfg={"embedding_provider": "local"})
    assert mode == "hybrid"
    assert corpus["customs"].id in {hit.section.id for hit in hits}


def test_hybrid_falls_back_when_vectors_unavailable(session, corpus, monkeypatch):
    def boom(*args, **kwargs):
        raise embeddings.Unavailable("没有向量")

    monkeypatch.setattr(embeddings, "search", boom)
    hits, mode = retrieval.hybrid(session, country="ZMB", topic="labor", terms={"解雇"},
                                  question="解雇", limit=5, cfg={"embedding_provider": "local"})
    assert mode == "bm25"
    assert hits, "向量不可用时仍应返回 BM25 结果"
