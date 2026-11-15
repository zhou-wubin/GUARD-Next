"""段落检索：SQL 预筛 + BM25 打分。

语料是中英法葡混排，10k 段左右。全量建倒排索引在内存里吃不消，所以改成两级：
1. SQL `LIKE` 先把"至少命中一个查询词"的段落筛出来（按国家和主题过滤，扫描量很小）；
2. 在候选段落上按 BM25 打分：tf 直接数出现次数，dl 用已存的字符数，df 用 SQL 统计。

词表由调用方给（中文问题已经过术语表扩展，会带外文词进来），这里只负责排序。
"""

import time
from dataclasses import dataclass

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import KnowledgeDocument, KnowledgeSection
from . import embeddings

K1, B = 1.2, 0.75
MAX_TERMS = 16


@dataclass
class Hit:
    section: KnowledgeSection
    document: KnowledgeDocument
    score: float


def pick_terms(terms: set[str], limit: int = MAX_TERMS) -> list[str]:
    """LIKE 预筛用的词：短词保召回，长词保精度。

    只按长度取长的会翻车——中文长短语在原文里常常不是一字不差，筛不出任何候选。
    """
    words = sorted({word.strip().lower() for word in terms if len(word.strip()) >= 2})
    short = [word for word in words if len(word) <= 3][:8]
    rest = [word for word in sorted(words, key=lambda word: (-len(word), word)) if word not in short]
    return (short + rest)[:limit]


def _escape(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def search(session: Session, *, country: str, topic: str, terms: set[str], as_of=None, limit: int = 4) -> list[Hit]:
    words = pick_terms(terms)
    if not words:
        return []
    conditions = [KnowledgeSection.country == country, KnowledgeSection.topic == topic]
    if as_of:
        conditions.append(or_(KnowledgeDocument.published_on.is_(None), KnowledgeDocument.published_on <= as_of))
    base = (select(KnowledgeSection, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeSection.document_id)
            .where(*conditions))

    total = _count(session, conditions, as_of)
    if not total:
        return []
    avg_stmt = select(func.avg(KnowledgeSection.chars))
    if as_of:
        avg_stmt = avg_stmt.join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeSection.document_id)
    avgdl = session.scalar(avg_stmt.where(*conditions)) or 1

    like = [KnowledgeSection.body.like(f"%{_escape(word)}%", escape="\\") for word in words]
    candidates = session.execute(base.where(or_(*like))).all()
    if not candidates and words:
        # 整组词都没命中时，退到最短的那个词再试一次
        fallback = min(words, key=len)
        candidates = session.execute(base.where(
            KnowledgeSection.body.like(f"%{_escape(fallback)}%", escape="\\"))).all()
    if not candidates:
        return []

    # df 只对查询词统计，8 次 count 也比重建索引便宜
    idf = {}
    for word in words:
        df = _count(session, conditions, as_of,
                    KnowledgeSection.body.like(f"%{_escape(word)}%", escape="\\"))
        idf[word] = 1.0 if df == 0 else max(0.05, __import__("math").log(1 + (total - df + 0.5) / (df + 0.5)))

    hits = []
    for section, document in candidates:
        heading = (section.heading or "").lower()
        body = section.body.lower()
        dl = max(section.chars, 1)
        score = 0.0
        for word in words:
            count = body.count(word)
            if not count:
                continue
            if word in heading:
                count += 3
            score += idf[word] * (count * (K1 + 1)) / (count + K1 * (1 - B + B * dl / avgdl))
        if score > 0:
            hits.append(Hit(section=section, document=document, score=score))
    hits.sort(key=lambda hit: -hit.score)
    return hits[:limit]


def _count(session: Session, conditions, as_of, extra=None) -> int:
    """按条件数段落；带 as_of 时要显式 join 文档表，否则会变成笛卡尔积。"""
    stmt = select(func.count(KnowledgeSection.id))
    if as_of:
        stmt = stmt.join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeSection.document_id)
    stmt = stmt.where(*conditions)
    if extra is not None:
        stmt = stmt.where(extra)
    return session.scalar(stmt) or 0


def hybrid(session: Session, *, country: str, topic: str, terms: set[str], question: str,
           as_of=None, limit: int = 4, cfg: dict | None = None) -> tuple[list[Hit], str]:
    """BM25 + 向量，用 RRF 融合；向量不可用时静默退回 BM25，模式会写进返回值。"""
    bm25 = search(session, country=country, topic=topic, terms=terms, as_of=as_of, limit=limit * 5)
    vector: list[tuple[int, float]] = []
    mode = "bm25"
    if cfg:
        try:
            vector = embeddings.search(session, cfg=cfg, country=country, topic=topic, question=question,
                                       as_of=as_of, limit=limit * 5)
            mode = "hybrid" if vector else "bm25"
        except embeddings.Unavailable:
            mode = "bm25"
    if not vector:
        return bm25[:limit], mode

    fused: dict[int, float] = {}
    pool: dict[int, Hit] = {hit.section.id: hit for hit in bm25}
    for rank, hit in enumerate(bm25):
        fused[hit.section.id] = fused.get(hit.section.id, 0.0) + 1 / (60 + rank + 1)
    for rank, (section_id, _score) in enumerate(vector):
        fused[section_id] = fused.get(section_id, 0.0) + 1 / (60 + rank + 1)
    missing = [sid for sid in fused if sid not in pool]
    if missing:
        rows = session.execute(
            select(KnowledgeSection, KnowledgeDocument)
            .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeSection.document_id)
            .where(KnowledgeSection.id.in_(missing))).all()
        for section, document in rows:
            pool[section.id] = Hit(section=section, document=document, score=0.0)
    ordered = sorted(fused.items(), key=lambda item: -item[1])
    return [pool[sid] for sid, _ in ordered if sid in pool][:limit], mode


def timed_search(session: Session, **kwargs) -> tuple[list[Hit], float]:
    started = time.perf_counter()
    hits = search(session, **kwargs)
    return hits, (time.perf_counter() - started) * 1000
