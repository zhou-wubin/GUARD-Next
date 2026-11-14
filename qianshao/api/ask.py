from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy.orm import Session

from ..db import get_session
from ..services import ask
from .deps import current_user

router = APIRouter(prefix="/api/v1", tags=["Guard Ask"], dependencies=[Depends(current_user)])


class AskIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=240)]
    topic: Literal["all", "risk", "opportunity", "project"] = "all"
    days: int | None = Field(default=None, ge=1, le=365)


@router.post("/ask")
def query(body: AskIn, session: Session = Depends(get_session)):
    return ask.answer(session, body.question, body.topic, body.days)
