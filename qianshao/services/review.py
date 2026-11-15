"""知识库复审：每份资料有「下次复核日期」，到期和过期的资料在管理台标出来。

判定顺序：
1. 有过复核记录 → 用最近一次的 `next_review_at`；
2. 没复核过 → 用发布日 + 间隔天数（默认 365 天，可在配置里改）；
3. 两者都没有 → 未登记，按"待安排"处理，不算过期但也不能说可信。
"""

from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import KnowledgeDocument, KnowledgeReview

DUE_SOON_DAYS = 30


def latest(session: Session, document_id: int) -> KnowledgeReview | None:
    return session.scalars(
        select(KnowledgeReview).where(KnowledgeReview.document_id == document_id)
        .order_by(KnowledgeReview.reviewed_at.desc(), KnowledgeReview.id.desc())).first()


def state(document: KnowledgeDocument, review: KnowledgeReview | None, today: date, interval_days: int = 365) -> dict:
    if review is not None:
        due = review.next_review_at
        reviewed_at = review.reviewed_at.date().isoformat()
        reviewed_by = review.reviewed_by
    else:
        due = document.published_on + timedelta(days=interval_days) if document.published_on else None
        reviewed_at = ""
        reviewed_by = ""
    if due is None:
        status = "unplanned"
    elif due < today:
        status = "overdue"
    elif (due - today).days <= DUE_SOON_DAYS:
        status = "due_soon"
    else:
        status = "ok"
    return {
        "status": status,
        "due": due.isoformat() if due else "",
        "days_left": (due - today).days if due else None,
        "reviewed_at": reviewed_at,
        "reviewed_by": reviewed_by,
        "note": review.note if review else "",
    }


def rows(session: Session, today: date | None = None, interval_days: int = 365) -> list[dict]:
    today = today or utcnow().date()
    documents = session.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.country,
                                                                  KnowledgeDocument.title)).all()
    reviews = {}
    for review in session.scalars(select(KnowledgeReview).order_by(KnowledgeReview.reviewed_at)).all():
        reviews[review.document_id] = review  # 后来的覆盖先前的
    out = []
    for document in documents:
        info = state(document, reviews.get(document.id), today, interval_days)
        out.append({"document_id": document.id, "country": document.country, "title": document.title,
                    "kind": document.kind, "published_on": document.published_on.isoformat() if document.published_on else "",
                    **info})
    return out


def summary(session: Session, today: date | None = None, interval_days: int = 365) -> dict:
    data = rows(session, today, interval_days)
    counts = {"ok": 0, "due_soon": 0, "overdue": 0, "unplanned": 0}
    for row in data:
        counts[row["status"]] += 1
    return {"counts": counts, "total": len(data)}


def record(session: Session, document_id: int, *, user: str, next_review_at: date | None, note: str = "") -> KnowledgeReview:
    document = session.get(KnowledgeDocument, document_id)
    if document is None:
        raise ValueError("没有找到这份资料")
    review = KnowledgeReview(document_id=document_id, reviewed_by=user, next_review_at=next_review_at, note=note[:2000])
    session.add(review)
    session.flush()
    return review
