from datetime import date, datetime

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint, false
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base, utcnow


class Source(Base):
    __tablename__ = "sources"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(20), default="rss")  # rss | html | gdelt | worldbank
    url: Mapped[str] = mapped_column(String(1000), default="")
    query: Mapped[str] = mapped_column(String(500), default="")  # gdelt 检索式；worldbank 附加查询参数
    language: Mapped[str] = mapped_column(String(10), default="en")
    credibility: Mapped[str] = mapped_column(String(20), default="mainstream")  # official | mainstream | local | social
    country_hint: Mapped[str] = mapped_column(String(3), default="")  # 本地媒体：文中没写国家时的兜底
    list_selector: Mapped[str] = mapped_column(String(300), default="")  # html：文章链接的 CSS 选择器
    link_pattern: Mapped[str] = mapped_column(String(300), default="")  # html：链接需匹配的正则
    fetch_full_text: Mapped[bool] = mapped_column(Boolean, default=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    public_listing: Mapped[bool] = mapped_column(Boolean, default=False, server_default=false())
    interval_min: Mapped[int] = mapped_column(Integer, default=60)
    last_fetched_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_status: Mapped[str] = mapped_column(String(20), default="")  # ok | error
    last_error: Mapped[str] = mapped_column(Text, default="")
    last_count: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Article(Base):
    __tablename__ = "articles"

    id: Mapped[int] = mapped_column(primary_key=True)
    source_id: Mapped[int | None] = mapped_column(ForeignKey("sources.id", ondelete="SET NULL"), index=True)
    url: Mapped[str] = mapped_column(String(1000))
    url_hash: Mapped[str] = mapped_column(String(40), unique=True, index=True)
    domain: Mapped[str] = mapped_column(String(200), default="")
    title: Mapped[str] = mapped_column(String(500), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    content: Mapped[str] = mapped_column(Text, default="")
    content_hash: Mapped[str] = mapped_column(String(40), default="", index=True)
    language: Mapped[str] = mapped_column(String(10), default="")
    published_at: Mapped[datetime | None] = mapped_column(DateTime)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    labels: Mapped[dict] = mapped_column(JSON, default=dict)
    labeler: Mapped[str] = mapped_column(String(10), default="")  # rule | llm | human
    relevant: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"), index=True)

    source: Mapped[Source | None] = relationship()
    event: Mapped["Event | None"] = relationship(back_populates="articles")


class Event(Base):
    __tablename__ = "events"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), default="risk", index=True)  # risk | opportunity
    title: Mapped[str] = mapped_column(String(500))
    summary: Mapped[str] = mapped_column(Text, default="")
    country: Mapped[str] = mapped_column(String(3), default="", index=True)
    countries: Mapped[list] = mapped_column(JSON, default=list)
    industry: Mapped[str] = mapped_column(String(30), default="other", index=True)
    segment: Mapped[str] = mapped_column(String(30), default="")
    subtypes: Mapped[list] = mapped_column(JSON, default=list)
    risk_tags: Mapped[list] = mapped_column(JSON, default=list)
    opportunity_type: Mapped[str] = mapped_column(String(30), default="")
    locations: Mapped[list] = mapped_column(JSON, default=list)
    organizations: Mapped[list] = mapped_column(JSON, default=list)
    mechanisms: Mapped[list] = mapped_column(JSON, default=list)
    severity: Mapped[str] = mapped_column(String(10), default="watch")  # high | medium | watch
    evidence_level: Mapped[str] = mapped_column(String(30), default="media_disclosure")
    china_related: Mapped[bool] = mapped_column(Boolean, default=False)
    event_date: Mapped[date] = mapped_column(Date, index=True)
    last_development_at: Mapped[date] = mapped_column(Date)  # 最近一次「新事态」的日期，旧闻新报不更新
    first_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    source_count: Mapped[int] = mapped_column(Integer, default=0)
    article_count: Mapped[int] = mapped_column(Integer, default=0)
    data_status: Mapped[str] = mapped_column(String(20), default="live")  # live | verified_sample | prototype_demo
    review_status: Mapped[str] = mapped_column(String(20), default="unreviewed")  # unreviewed | confirmed | rejected
    labels_locked: Mapped[bool] = mapped_column(Boolean, default=False)  # 人工修正后不再被自动打标覆盖
    attribution_note: Mapped[str] = mapped_column(Text, default="")
    evidence_note: Mapped[str] = mapped_column(Text, default="")

    articles: Mapped[list[Article]] = relationship(back_populates="event")
    relations: Mapped[list["Relation"]] = relationship(back_populates="event", cascade="all, delete-orphan")


class Project(Base):
    __tablename__ = "projects"

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(30), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    country: Mapped[str] = mapped_column(String(3))
    industry: Mapped[str] = mapped_column(String(30))
    segment: Mapped[str] = mapped_column(String(30), default="")
    subtype: Mapped[str] = mapped_column(String(30), default="")
    region: Mapped[str] = mapped_column(String(200), default="")
    location: Mapped[str] = mapped_column(String(300), default="")
    status: Mapped[str] = mapped_column(String(20), default="operating")  # operating | construction | prospect
    owner: Mapped[str] = mapped_column(String(100), default="")
    followed: Mapped[bool] = mapped_column(Boolean, default=True)
    note: Mapped[str] = mapped_column(Text, default="")
    data_status: Mapped[str] = mapped_column(String(20), default="live")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    dependencies: Mapped[list["Dependency"]] = relationship(
        back_populates="project", cascade="all, delete-orphan", order_by="Dependency.id"
    )
    relations: Mapped[list["Relation"]] = relationship(back_populates="project", cascade="all, delete-orphan")


class Dependency(Base):
    __tablename__ = "dependencies"

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))  # site | route | provider | contract | port | airport | power | supplier | water
    name: Mapped[str] = mapped_column(String(200))
    aliases: Mapped[list] = mapped_column(JSON, default=list)
    mechanism: Mapped[str] = mapped_column(String(20), default="")  # aviation | port | power | road | rail | water
    note: Mapped[str] = mapped_column(Text, default="")

    project: Mapped[Project] = relationship(back_populates="dependencies")


class Relation(Base):
    __tablename__ = "relations"
    __table_args__ = (UniqueConstraint("event_id", "project_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    tier: Mapped[str] = mapped_column(String(20), index=True)  # direct_verified | pending | indirect | weak | rejected
    basis: Mapped[list] = mapped_column(JSON, default=list)  # 自动匹配依据 [{type, detail}]
    questions: Mapped[list] = mapped_column(JSON, default=list)  # 需要回答的核实问题
    missing: Mapped[list] = mapped_column(JSON, default=list)  # 还缺的证据
    relation_evidence: Mapped[list] = mapped_column(JSON, default=list)  # [{kind, detail, source_url}]
    disruption_evidence: Mapped[dict | None] = mapped_column(JSON)  # {detail, source_url}
    reviewer: Mapped[str] = mapped_column(String(100), default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    event: Mapped[Event] = relationship(back_populates="relations")
    project: Mapped[Project] = relationship(back_populates="relations")


class Alert(Base):
    __tablename__ = "alerts"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), index=True)  # strong | watch | weak | opportunity
    dedup_key: Mapped[str] = mapped_column(String(120), unique=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"))
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    relation_id: Mapped[int | None] = mapped_column(ForeignKey("relations.id", ondelete="CASCADE"))
    title: Mapped[str] = mapped_column(String(500))
    body: Mapped[dict] = mapped_column(JSON, default=dict)  # {hit, tier, action}
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    pushed_at: Mapped[datetime | None] = mapped_column(DateTime)


class Follow(Base):
    __tablename__ = "follows"
    __table_args__ = (UniqueConstraint("target_type", "target_value"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    target_type: Mapped[str] = mapped_column(String(20))  # country | industry | risk_tag | project | event
    target_value: Mapped[str] = mapped_column(String(100))
    pref: Mapped[str] = mapped_column(String(10), default="all")  # major | all
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class FetchRun(Base):
    __tablename__ = "fetch_runs"

    id: Mapped[int] = mapped_column(primary_key=True)
    trigger: Mapped[str] = mapped_column(String(20), default="manual")
    status: Mapped[str] = mapped_column(String(20), default="running")  # running | ok | partial | error
    started_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    sources: Mapped[int] = mapped_column(Integer, default=0)
    fetched: Mapped[int] = mapped_column(Integer, default=0)
    new_articles: Mapped[int] = mapped_column(Integer, default=0)
    relevant: Mapped[int] = mapped_column(Integer, default=0)
    new_events: Mapped[int] = mapped_column(Integer, default=0)
    updated_events: Mapped[int] = mapped_column(Integer, default=0)
    new_relations: Mapped[int] = mapped_column(Integer, default=0)
    new_alerts: Mapped[int] = mapped_column(Integer, default=0)
    llm_calls: Mapped[int] = mapped_column(Integer, default=0)
    errors: Mapped[list] = mapped_column(JSON, default=list)


# ---------------------------------------------------------------- 账号、会话、设置（v0.2 前后台分离）
class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    display_name: Mapped[str] = mapped_column(String(100), default="")
    password_hash: Mapped[str] = mapped_column(String(300))
    role: Mapped[str] = mapped_column(String(20), default="viewer")  # admin | operator | analyst | viewer
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime)


class RegistrationRequest(Base):
    __tablename__ = "registration_requests"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50), unique=True)
    display_name: Mapped[str] = mapped_column(String(100))
    organization: Mapped[str] = mapped_column(String(160))
    password_hash: Mapped[str | None] = mapped_column(String(300))
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    submitted_ip: Mapped[str] = mapped_column(String(64))


class AuthSession(Base):
    """服务端会话：Cookie 里只放随机令牌，库里存它的哈希，可随时吊销。"""

    __tablename__ = "auth_sessions"

    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    ip: Mapped[str] = mapped_column(String(64), default="")
    user_agent: Mapped[str] = mapped_column(String(300), default="")

    user: Mapped[User] = relationship()


class LoginEvent(Base):
    __tablename__ = "login_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(50))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    success: Mapped[bool] = mapped_column(Boolean)
    ip: Mapped[str] = mapped_column(String(64), default="")
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Setting(Base):
    """后台可改的配置。只存改动过的项，没有记录时用代码 / .env 里的默认值。"""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)  # {"v": 实际值}，统一包一层避免 JSON 标量在各数据库里的差异
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(50), default="")


class LlmUsage(Base):
    """大模型调用量按天累计，用于每日上限和费用统计。"""

    __tablename__ = "llm_usage"
    __table_args__ = (UniqueConstraint("day", "model"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    day: Mapped[date] = mapped_column(Date, index=True)
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(60))
    calls: Mapped[int] = mapped_column(Integer, default=0)
    failures: Mapped[int] = mapped_column(Integer, default=0)
    input_tokens: Mapped[int] = mapped_column(Integer, default=0)
    output_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_write_tokens: Mapped[int] = mapped_column(Integer, default=0)
    cache_read_tokens: Mapped[int] = mapped_column(Integer, default=0)


class TermOverride(Base):
    """后台对标签词典的改动：在代码默认词条上增删，或新增地名 / 机构条目。"""

    __tablename__ = "term_overrides"
    __table_args__ = (UniqueConstraint("group", "key"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    group: Mapped[str] = mapped_column(String(20))  # risk_tag | industry | segment | subtype | opportunity | mechanism | severity | china | foreign | country | place | org
    key: Mapped[str] = mapped_column(String(100))
    added: Mapped[list] = mapped_column(JSON, default=list)
    removed: Mapped[list] = mapped_column(JSON, default=list)
    meta: Mapped[dict] = mapped_column(JSON, default=dict)  # 新增地名：{country, zh}
    is_new: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_by: Mapped[str] = mapped_column(String(50), default="")


# ---------------------------------------------------------------- 数据质量与操作日志（v0.2 第三步）
class CorrectionSuggestion(Base):
    """前台分析师对事件标签提出的纠错建议，由运营在管理台审核后生效。"""

    __tablename__ = "correction_suggestions"

    id: Mapped[int] = mapped_column(primary_key=True)
    event_id: Mapped[int] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    username: Mapped[str] = mapped_column(String(50), default="")
    changes: Mapped[dict] = mapped_column(JSON, default=dict)  # 建议改成的值，字段同 EventPatch
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)  # pending | accepted | rejected
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    reviewer: Mapped[str] = mapped_column(String(50), default="")
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime)
    review_note: Mapped[str] = mapped_column(Text, default="")

    event: Mapped[Event] = relationship()


class AuditLog(Base):
    """谁、什么时候、改了什么。配置和词典的改动带改前改后的值，可以回滚。"""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    username: Mapped[str] = mapped_column(String(50), default="")
    action: Mapped[str] = mapped_column(String(40), index=True)
    target_type: Mapped[str] = mapped_column(String(30), default="")
    target_id: Mapped[str] = mapped_column(String(120), default="")
    summary: Mapped[str] = mapped_column(Text, default="")
    before: Mapped[dict | None] = mapped_column(JSON)
    after: Mapped[dict | None] = mapped_column(JSON)
    revertible: Mapped[bool] = mapped_column(Boolean, default=False)
    reverted_at: Mapped[datetime | None] = mapped_column(DateTime)
    reverted_by: Mapped[str] = mapped_column(String(50), default="")


class KnowledgeClause(Base):
    __tablename__ = "knowledge_clauses"

    id: Mapped[int] = mapped_column(primary_key=True)
    country: Mapped[str] = mapped_column(String(3), index=True)
    topic: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(240))
    authority: Mapped[str] = mapped_column(String(160))
    reference: Mapped[str] = mapped_column(String(160))
    url: Mapped[str] = mapped_column(String(1200), default="")
    body: Mapped[str] = mapped_column(Text)
    effective_from: Mapped[date | None] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    source_type: Mapped[str] = mapped_column(String(20))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class KnowledgeDocument(Base):
    """一份原始资料（PDF / HTML）：国别指南、税收指南、法条、公报。正文不在这里，按段落存。"""

    __tablename__ = "knowledge_documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    country: Mapped[str] = mapped_column(String(3), index=True)
    title: Mapped[str] = mapped_column(String(240))
    authority: Mapped[str] = mapped_column(String(160), default="")
    kind: Mapped[str] = mapped_column(String(24), default="guide")  # guide | tax_guide | statute | gazette | other
    language: Mapped[str] = mapped_column(String(8), default="zh")
    url: Mapped[str] = mapped_column(String(1200), default="")
    version: Mapped[str] = mapped_column(String(80), default="")
    published_on: Mapped[date | None] = mapped_column(Date)
    fetched_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sha256: Mapped[str] = mapped_column(String(64), index=True, unique=True)
    local_path: Mapped[str] = mapped_column(String(400), default="")
    pages: Mapped[int] = mapped_column(Integer, default=0)
    sections: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="parsed")  # parsed | failed | skipped
    note: Mapped[str] = mapped_column(Text, default="")
    sections_rel = relationship("KnowledgeSection", back_populates="document", cascade="all, delete-orphan")


class KnowledgeSection(Base):
    """从原文切出来的可检索片段，带页码，用来给回答做引用。"""

    __tablename__ = "knowledge_sections"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    country: Mapped[str] = mapped_column(String(3), index=True)
    topic: Mapped[str] = mapped_column(String(20), index=True)  # law | tax | labor | customs
    heading: Mapped[str] = mapped_column(String(240), default="")
    body: Mapped[str] = mapped_column(Text)
    page_from: Mapped[int] = mapped_column(Integer, default=0)
    page_to: Mapped[int] = mapped_column(Integer, default=0)
    chars: Mapped[int] = mapped_column(Integer, default=0)
    document = relationship("KnowledgeDocument", back_populates="sections_rel")


class KnowledgeEmbedding(Base):
    """段落的向量。同一段可以有多家模型的结果，检索时只用当前配置的那一份。"""

    __tablename__ = "knowledge_embeddings"
    __table_args__ = (UniqueConstraint("section_id", "provider", "model"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    section_id: Mapped[int] = mapped_column(ForeignKey("knowledge_sections.id", ondelete="CASCADE"), index=True)
    provider: Mapped[str] = mapped_column(String(20))
    model: Mapped[str] = mapped_column(String(120))
    dim: Mapped[int] = mapped_column(Integer)
    vector: Mapped[bytes] = mapped_column(LargeBinary)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class KnowledgeReview(Base):
    """资料的复核记录。一份资料可以多次复核，取最近一次作为下次复核的依据。"""

    __tablename__ = "knowledge_reviews"

    id: Mapped[int] = mapped_column(primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("knowledge_documents.id", ondelete="CASCADE"), index=True)
    reviewed_by: Mapped[str] = mapped_column(String(120), default="")
    reviewed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    next_review_at: Mapped[date | None] = mapped_column(Date)
    note: Mapped[str] = mapped_column(Text, default="")


class Decision(Base):
    __tablename__ = "decisions"
    __table_args__ = (UniqueConstraint("project_id", "event_id"),)

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id", ondelete="SET NULL"), index=True)
    event_id: Mapped[int | None] = mapped_column(ForeignKey("events.id", ondelete="SET NULL"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class DecisionRevision(Base):
    __tablename__ = "decision_revisions"

    decision_id: Mapped[str] = mapped_column(ForeignKey("decisions.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    actor: Mapped[str] = mapped_column(String(100))
    action: Mapped[str] = mapped_column(String(30))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class DecisionAccessKey(Base):
    """单实例合作方凭证；只允许读取绑定项目的已发布结果。"""

    __tablename__ = "decision_access_keys"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    digest: Mapped[str] = mapped_column(String(64), unique=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    label: Mapped[str] = mapped_column(String(100))
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime)


# 产品内容与客户权益；客户账号不继承内部项目工作台权限。
class Membership(Base):
    __tablename__ = "memberships"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProcurementFollow(Base):
    __tablename__ = "procurement_follows"
    __table_args__ = (UniqueConstraint("user_id", "article_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    stage: Mapped[str] = mapped_column(String(20), default="saved")
    note: Mapped[str] = mapped_column(Text, default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProcurementSearch(Base):
    __tablename__ = "procurement_searches"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    filters: Mapped[dict] = mapped_column(JSON, default=dict)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class EditorialEntry(Base):
    __tablename__ = "editorial_entries"
    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(160), unique=True)
    kind: Mapped[str] = mapped_column(String(24), index=True)
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text, default="")
    body: Mapped[str] = mapped_column(Text, default="")
    country: Mapped[str] = mapped_column(String(3), default="")
    industry: Mapped[str] = mapped_column(String(80), default="")
    tags: Mapped[list] = mapped_column(JSON, default=list)
    authorship: Mapped[str] = mapped_column(String(20), default="reference")
    author: Mapped[str] = mapped_column(String(160), default="")
    source_name: Mapped[str] = mapped_column(String(180), default="")
    source_url: Mapped[str] = mapped_column(String(1200), default="")
    source_date: Mapped[date | None] = mapped_column(Date)
    visibility: Mapped[str] = mapped_column(String(16), default="public")
    status: Mapped[str] = mapped_column(String(16), default="draft", index=True)
    event_start: Mapped[date | None] = mapped_column(Date, index=True)
    event_end: Mapped[date | None] = mapped_column(Date)
    deadline: Mapped[date | None] = mapped_column(Date)
    venue: Mapped[str] = mapped_column(String(240), default="")
    organizer: Mapped[str] = mapped_column(String(200), default="")
    participation: Mapped[str] = mapped_column(String(160), default="")
    source_checked_at: Mapped[datetime | None] = mapped_column(DateTime)
    source_check_status: Mapped[str] = mapped_column(String(20), default="unchecked")
    source_hash: Mapped[str] = mapped_column(String(64), default="")
    source_error: Mapped[str] = mapped_column(String(300), default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MembershipRequest(Base):
    __tablename__ = "membership_requests"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    note: Mapped[str] = mapped_column(String(1000), default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    submitted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientServiceRequest(Base):
    __tablename__ = "client_service_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    service: Mapped[str] = mapped_column(String(30))
    title: Mapped[str] = mapped_column(String(160))
    country: Mapped[str] = mapped_column(String(100), default="")
    industry: Mapped[str] = mapped_column(String(100), default="")
    brief: Mapped[str] = mapped_column(Text)
    notice_id: Mapped[int | None] = mapped_column(ForeignKey("articles.id"))
    status: Mapped[str] = mapped_column(String(20), default="submitted", index=True)
    owner_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    internal_note: Mapped[str] = mapped_column(Text, default="")
    quote_cny: Mapped[int | None] = mapped_column(Integer)  # 整数元；报价不代表已付款。
    scope: Mapped[str] = mapped_column(Text, default="")
    due_date: Mapped[date | None] = mapped_column(Date)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientServicePark(Base):
    """A submitted selection and its public snapshot, independent of a client project."""
    __tablename__ = "client_service_parks"
    request_id: Mapped[int] = mapped_column(ForeignKey("client_service_requests.id"), primary_key=True)
    park_id: Mapped[str] = mapped_column(String(100), index=True)
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientServiceMessage(Base):
    __tablename__ = "client_service_messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    request_id: Mapped[int] = mapped_column(ForeignKey("client_service_requests.id"), index=True)
    author_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    author_role: Mapped[str] = mapped_column(String(20))  # customer | team | system
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientProject(Base):
    """客户私有台账，不复用团队共享 projects 表。"""
    __tablename__ = "client_projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    country: Mapped[str] = mapped_column(String(3), index=True)
    industry: Mapped[str] = mapped_column(String(30))
    stage: Mapped[str] = mapped_column(String(20), default="investigating")
    location: Mapped[str] = mapped_column(String(300), default="")
    manager: Mapped[str] = mapped_column(String(100), default="")
    dependencies: Mapped[list] = mapped_column(JSON, default=list)
    note: Mapped[str] = mapped_column(Text, default="")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientProjectNotice(Base):
    __tablename__ = "client_project_notices"
    __table_args__ = (UniqueConstraint("project_id", "article_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("client_projects.id"), index=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"))
    snapshot: Mapped[dict] = mapped_column(JSON, default=dict)
    saved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientProjectCheck(Base):
    __tablename__ = "client_project_checks"
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("client_projects.id"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    dependency: Mapped[str] = mapped_column(String(300), default="")
    observation: Mapped[str] = mapped_column(Text, default="")
    action: Mapped[str] = mapped_column(Text, default="")
    evidence_url: Mapped[str] = mapped_column(String(1000), default="")
    due_date: Mapped[date | None] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="open")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientProjectService(Base):
    __tablename__ = "client_project_services"
    request_id: Mapped[int] = mapped_column(ForeignKey("client_service_requests.id"), primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("client_projects.id"), index=True)


class ProductEntitlement(Base):
    __tablename__ = "product_entitlements"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    product: Mapped[str] = mapped_column(String(30), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime)
    scope: Mapped[dict] = mapped_column(JSON, default=dict)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ClientPreference(Base):
    __tablename__ = "client_preferences"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    countries: Mapped[list] = mapped_column(JSON, default=list)
    industries: Mapped[list] = mapped_column(JSON, default=list)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SavedNoticeSnapshot(Base):
    __tablename__ = "saved_notice_snapshots"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id"), primary_key=True)
    data: Mapped[dict] = mapped_column(JSON, default=dict)
    saved_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class ProcurementRevision(Base):
    """Observed official notice changes; not a verified customer project impact."""
    __tablename__ = "procurement_revisions"
    id: Mapped[int] = mapped_column(primary_key=True)
    article_id: Mapped[int] = mapped_column(ForeignKey("articles.id", ondelete="CASCADE"), index=True)
    before: Mapped[dict] = mapped_column(JSON, default=dict)
    after: Mapped[dict] = mapped_column(JSON)
    changed_fields: Mapped[list] = mapped_column(JSON, default=list)
    observed_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ProcurementUpdateRead(Base):
    __tablename__ = "procurement_update_reads"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    revision_id: Mapped[int] = mapped_column(ForeignKey("procurement_revisions.id", ondelete="CASCADE"), primary_key=True)
    read_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
