from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import taxonomy as tx
from ..db import get_session
from ..models import KnowledgeClause, User
from ..services import ask_chat, audit, auth, knowledge, review
from .deps import current_user, require

router = APIRouter(tags=["Guard Ask 知识库"])
DB = Depends(get_session)
ADMIN = Depends(require("admin"))
Topic = Literal["law", "tax", "labor", "customs"]
Country = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]


class ClauseIn(BaseModel):
    country: Country
    topic: Topic
    title: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=240)]
    authority: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=160)]
    reference: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=160)]
    url: str = Field(default="", max_length=1200)
    body: Annotated[str, StringConstraints(strip_whitespace=True, min_length=20, max_length=24000)]
    effective_from: date | None = None
    effective_to: date | None = None
    source_type: Literal["official", "internal"]
    active: bool = True

    @model_validator(mode="after")
    def validate_source(self):
        if self.country not in tx.COUNTRY_ZH:
            raise ValueError("请选择 GUARD 支持的国家")
        if (self.url or self.source_type == "official") and not knowledge.public_url(self.url):
            raise ValueError("官方资料须填写 HTTPS 原文地址")
        if self.effective_from and self.effective_to and self.effective_from > self.effective_to:
            raise ValueError("失效日期早于生效日期")
        return self


class QuestionIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]
    country: Country
    topic: Topic
    as_of: date = Field(default_factory=date.today)
    use_model: bool = False
    web_query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=75)] | None = None


class ReviewIn(BaseModel):
    next_review_at: date | None = None
    note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] = ""


class ChatContext(BaseModel):
    country: Country | None = None
    topic: Topic | Literal["profile"] | None = None
    concepts: list[Annotated[str, StringConstraints(max_length=20)]] = Field(default_factory=list, max_length=16)
    as_of: date | None = None

    @model_validator(mode="after")
    def validate_country(self):
        if self.country is not None and self.country not in tx.COUNTRY_ZH:
            raise ValueError("请选择 GUARD 支持的国家")
        return self


class ChatIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=500)]
    context: ChatContext | None = None
    on: date = Field(default_factory=date.today)
    use_model: bool = False
    use_web: bool = False


@router.post("/api/v1/ask/chat")
def chat(body: ChatIn, session: Session = DB, user: User = Depends(current_user)):
    return ask_chat.respond(session, **body.model_dump(), include_internal=auth.has_role(user, "analyst"))


@router.post("/api/v1/ask/research")
def research(body: QuestionIn, session: Session = DB, user: User = Depends(current_user)):
    if body.country not in tx.COUNTRY_ZH:
        raise HTTPException(422, "请选择 GUARD 支持的国家")
    return knowledge.answer(session, **body.model_dump(), include_internal=auth.has_role(user, "analyst"))


@router.get("/api/admin/knowledge", dependencies=[ADMIN])
def clauses(session: Session = DB):
    return [knowledge.clause_out(row) for row in session.scalars(select(KnowledgeClause).order_by(KnowledgeClause.id.desc()))]


@router.get("/api/admin/knowledge/overview", dependencies=[ADMIN])
def overview(session: Session = DB):
    """覆盖率看板：文档清单 + 12 国 × 4 主题的段落/卡片分布。"""
    from sqlalchemy import func

    from ..focus import FOCUS_COUNTRIES
    from ..models import KnowledgeDocument, KnowledgeSection
    from ..services import embeddings
    from ..services import settings as config_store
    from ..services.knowledge_ingest import coverage

    matrix = coverage(session, [(iso, tx.COUNTRY_ZH[iso]) for iso in FOCUS_COUNTRIES])
    documents = [{
        "id": row.id, "country": row.country, "title": row.title, "kind": row.kind, "version": row.version,
        "language": row.language, "pages": row.pages, "sections": row.sections, "url": row.url,
        "published_on": row.published_on.isoformat() if row.published_on else "",
    } for row in session.scalars(select(KnowledgeDocument).order_by(KnowledgeDocument.country, KnowledgeDocument.title))]
    topic_rows = dict(session.execute(
        select(KnowledgeSection.topic, func.count()).group_by(KnowledgeSection.topic)).all())
    cfg = config_store.get_all(session)
    provider = cfg.get("embedding_provider") or "off"
    model = cfg.get("embedding_model") or ""
    sections_total = session.scalar(select(func.count()).select_from(KnowledgeSection)) or 0
    vectors = embeddings.count(session, provider, model) if provider != "off" else 0
    return {
        "totals": {
            "documents": len(documents),
            "sections": session.scalar(select(func.count()).select_from(KnowledgeSection)) or 0,
            "chars": session.scalar(select(func.sum(KnowledgeSection.chars))) or 0,
            "clauses": session.scalar(select(func.count()).select_from(KnowledgeClause)) or 0,
            "statutes": sum(1 for row in documents if row["kind"] == "statute"),
        },
        "topics": topic_rows,
        "embedding": {"provider": provider, "model": model, "sections": vectors, "total": sections_total},
        "documents": documents,
        "coverage": matrix,
    }


@router.get("/api/admin/knowledge/reviews", dependencies=[ADMIN])
def reviews(session: Session = DB):
    from ..services import settings as config_store

    interval = int(config_store.get_all(session).get("review_interval_days") or 365)
    return {"summary": review.summary(session, interval_days=interval),
            "items": review.rows(session, interval_days=interval), "interval_days": interval}


@router.post("/api/admin/knowledge/{document_id}/review", dependencies=[ADMIN])
def record_review(document_id: int, body: ReviewIn, session: Session = DB, user: User = ADMIN):
    try:
        row = review.record(session, document_id, user=user.username, next_review_at=body.next_review_at, note=body.note)
    except ValueError as exc:
        raise HTTPException(404, str(exc)) from None
    audit.record(session, user, "knowledge.review", "knowledge", document_id,
                 f"复核资料 #{document_id}" + (f"，下次 {body.next_review_at}" if body.next_review_at else ""))
    session.commit()
    return {"ok": True, "id": row.id, "next_review_at": row.next_review_at.isoformat() if row.next_review_at else ""}


@router.get("/api/admin/knowledge/{clause_id}", dependencies=[ADMIN])
def clause(clause_id: int, session: Session = DB):
    row = session.get(KnowledgeClause, clause_id)
    if row is None:
        raise HTTPException(404, "没有找到这条资料")
    return knowledge.clause_out(row, include_body=True)


@router.post("/api/admin/knowledge", status_code=201)
def create_clause(body: ClauseIn, session: Session = DB, user: User = ADMIN):
    row = KnowledgeClause(**body.model_dump())
    session.add(row)
    session.flush()
    audit.record(session, user, "knowledge.create", "knowledge", row.id, f"添加资料 {row.title}")
    session.commit()
    return knowledge.clause_out(row)


@router.put("/api/admin/knowledge/{clause_id}")
def update_clause(clause_id: int, body: ClauseIn, session: Session = DB, user: User = ADMIN):
    row = session.get(KnowledgeClause, clause_id)
    if row is None:
        raise HTTPException(404, "没有找到这条资料")
    for key, value in body.model_dump().items():
        setattr(row, key, value)
    audit.record(session, user, "knowledge.update", "knowledge", row.id, f"更新资料 {row.title}")
    session.commit()
    return knowledge.clause_out(row)
