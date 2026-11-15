"""知识库检索评测：一组中文问题，看命中的文档对不对、快不快。

同时跑"旧版词面打分"作为基线，便于判断 BM25 到底有没有提升。
"""

import time

from sqlalchemy import or_, select

from .. import taxonomy as tx
from ..models import KnowledgeDocument, KnowledgeSection
from . import knowledge, retrieval


def _hit(matches: list[str], expect: list[str]) -> bool:
    text = " ".join(matches).lower()
    return any(word.lower() in text for word in expect)


def _titles(rows, key="title") -> list[str]:
    return [row[key] if isinstance(row, dict) else row.document.title for row in rows]


def evaluate(session, cases: list[dict], limit: int = 3, cfg: dict | None = None) -> dict:
    rows, times_new, times_old = [], [], []
    for case in cases:
        question, country, topic = case["question"], case["country"], case["topic"]
        expected = case["expect"]

        started = time.perf_counter()
        new_rows = knowledge.retrieve_sections(session, country, topic, question, as_of=case.get("as_of"), limit=limit, cfg=cfg)
        times_new.append((time.perf_counter() - started) * 1000)
        new_titles = _titles(new_rows)

        started = time.perf_counter()
        old_rows = _legacy(session, country, topic, question, limit=limit)
        times_old.append((time.perf_counter() - started) * 1000)
        old_titles = _titles(old_rows)

        fact = case.get("fact", [])
        fact = [fact] if isinstance(fact, str) else list(fact)
        new_text = " ".join(row["body"] for row in new_rows).lower()
        old_text = " ".join(row["body"] for row in old_rows).lower()
        new_fact = bool(fact) and any(alt.lower() in new_text for alt in fact)
        old_fact = bool(fact) and any(alt.lower() in old_text for alt in fact)
        rows.append({
            "question": question, "country": country, "topic": topic,
            "expect": expected, "fact": fact, "new_fact": new_fact, "old_fact": old_fact,
            "new": new_titles, "new_hit1": bool(new_titles) and _hit(new_titles[:1], expected),
            "new_hit3": _hit(new_titles, expected),
            "old": old_titles, "old_hit1": bool(old_titles) and _hit(old_titles[:1], expected),
            "old_hit3": _hit(old_titles, expected),
        })
    count = len(rows) or 1
    with_fact = [row for row in rows if row["fact"]]
    return {
        "rows": rows,
        "summary": {
            "fact_cases": len(with_fact),
            "new_fact": sum(1 for row in with_fact if row["new_fact"]) / (len(with_fact) or 1),
            "old_fact": sum(1 for row in with_fact if row["old_fact"]) / (len(with_fact) or 1),
            "cases": len(rows),
            "new_hit1": sum(1 for row in rows if row["new_hit1"]) / count,
            "new_hit3": sum(1 for row in rows if row["new_hit3"]) / count,
            "old_hit1": sum(1 for row in rows if row["old_hit1"]) / count,
            "old_hit3": sum(1 for row in rows if row["old_hit3"]) / count,
            "new_ms": sum(times_new) / count,
            "old_ms": sum(times_old) / count,
        },
    }


def _legacy(session, country, topic, question, limit=3):
    """旧版打分：全表扫、词频累加、按长度折扣。只用于对照。"""
    terms = knowledge.terms(question, country)
    rows = session.execute(
        select(KnowledgeSection, KnowledgeDocument)
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeSection.document_id)
        .where(KnowledgeSection.country == country, KnowledgeSection.topic == topic)
    ).all()
    scored = []
    for section, document in rows:
        heading = tx.normalize(section.heading).lower()
        body = tx.normalize(section.body).lower()
        score = sum(3 if word in heading else min(body.count(word), 3) for word in terms)
        if score >= 2:
            scored.append((score / (1 + len(section.body) / 1500), section, document))
    scored.sort(key=lambda row: (-row[0], row[1].id))
    return [{"title": document.title, "body": section.body} for _, section, document in scored[:limit]]
