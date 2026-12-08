from datetime import date
from typing import Literal
from urllib.parse import parse_qsl

from pydantic import BaseModel, Field, model_validator

from .pipeline.fetchers import NEWSDATA_URL


class DependencyIn(BaseModel):
    kind: str
    name: str = Field(min_length=1)
    aliases: list[str] = []
    mechanism: str = ""
    note: str = ""


class ProjectIn(BaseModel):
    code: str = Field(min_length=1)
    name: str = Field(min_length=1)
    country: str = Field(min_length=3, max_length=3)
    industry: str
    segment: str = ""
    subtype: str = ""
    region: str = ""
    location: str = ""
    status: Literal["operating", "construction", "prospect"] = "operating"
    owner: str = ""
    followed: bool = True
    note: str = ""
    dependencies: list[DependencyIn] = []


class EventPatch(BaseModel):
    """人工修正事件标签。提交任何一个标签字段都会锁定标签，之后自动打标不再覆盖。"""

    title: str | None = None
    summary: str | None = None
    kind: Literal["risk", "opportunity"] | None = None
    country: str | None = None
    countries: list[str] | None = None
    industry: str | None = None
    segment: str | None = None
    subtypes: list[str] | None = None
    risk_tags: list[str] | None = None
    opportunity_type: str | None = None
    severity: Literal["high", "medium", "watch"] | None = None
    locations: list[str] | None = None
    organizations: list[str] | None = None
    mechanisms: list[str] | None = None
    china_related: bool | None = None
    event_date: date | None = None
    evidence_level: Literal["fact", "media_disclosure", "analysis_hypothesis"] | None = None
    review_status: Literal["unreviewed", "confirmed", "rejected"] | None = None
    attribution_note: str | None = None


class EvidenceItem(BaseModel):
    kind: Literal["location", "route", "provider", "contract", "proximity"]
    detail: str
    source_url: str = ""


class Disruption(BaseModel):
    detail: str
    source_url: str = ""


class VerifyIn(BaseModel):
    relation_evidence: list[EvidenceItem] = []
    disruption_evidence: Disruption | None = None
    reviewer: str = ""
    note: str = ""


class ReasonIn(BaseModel):
    reason: str = ""
    reviewer: str = ""


class SourceIn(BaseModel):
    name: str = Field(min_length=1)
    kind: Literal["rss", "html", "gdelt", "worldbank", "newsdata"] = "rss"
    url: str = ""
    query: str = ""
    language: str = "en"
    credibility: Literal["official", "mainstream", "local", "social"] = "mainstream"
    country_hint: str = ""
    list_selector: str = ""
    link_pattern: str = ""
    fetch_full_text: bool = True
    enabled: bool = True
    public_listing: bool = False
    interval_min: int = Field(default=60, ge=5)

    @model_validator(mode="after")
    def validate_newsdata(self):
        if self.kind == "newsdata":
            if self.url not in ("", NEWSDATA_URL):
                raise ValueError("NewsData.io 请使用官方 Latest News 接口或留空")
            if any(key.casefold() == "apikey" for key, _ in parse_qsl(self.query)):
                raise ValueError("NewsData.io 密钥请通过服务环境变量配置")
        return self


class FollowIn(BaseModel):
    target_type: Literal["country", "industry", "risk_tag", "project", "event"]
    target_value: str = Field(min_length=1)
    pref: Literal["major", "all"] = "all"
