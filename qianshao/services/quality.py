"""数据质量：纠错建议审核、事件合并 / 拆分、疑似重复事件。

人工合并或拆分过的事件会锁定标签，之后「重新打标」不会把它们拆回去或合回去。
"""

from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import Alert, Article, CorrectionSuggestion, Event, Relation, Source, User
from ..pipeline.cluster import _jaccard, tokens
from ..pipeline.labeler import SEVERITY_ORDER, Labels, rule_label
from ..pipeline.runner import process_events
from ..rules import HUMAN_TIERS, TIER_RANK, evidence_level, today
from ..schemas import EventPatch
from .settings import cached

LABEL_FIELDS = ("title", "summary", "kind", "country", "countries", "industry", "segment", "subtypes", "risk_tags",
                "opportunity_type", "severity", "locations", "organizations", "mechanisms", "china_related",
                "event_date", "evidence_level", "review_status", "attribution_note")


def event_snapshot(ev: Event, fields=LABEL_FIELDS) -> dict:
    out = {}
    for f in fields:
        value = getattr(ev, f)
        out[f] = value.isoformat() if hasattr(value, "isoformat") else value
    return out


def same_value(a, b) -> bool:
    """多选字段（标签、国家等）只是顺序不同，不算改动。"""
    if isinstance(a, list) and isinstance(b, list):
        return sorted(map(str, a)) == sorted(map(str, b))
    return a == b


def apply_event_changes(session: Session, ev: Event, changes: dict) -> int:
    """人工修正标签：写入字段、锁定标签、重新匹配项目。返回新生成的提醒数。"""
    for key, value in changes.items():
        setattr(ev, key, value)
    if "event_date" in changes:
        ev.last_development_at = max(ev.last_development_at, ev.event_date)
    if set(changes) - {"review_status"}:
        ev.labels_locked = True
    session.flush()
    _, alerts = process_events(session, {ev.id: "development"})
    return len(alerts)


# ---------------------------------------------------------------- 纠错建议
def create_suggestion(session: Session, ev: Event, user: User, changes: dict, reason: str) -> CorrectionSuggestion:
    clean = EventPatch.model_validate(changes).model_dump(mode="json", exclude_unset=True)
    current = event_snapshot(ev, clean)
    clean = {k: v for k, v in clean.items() if not same_value(current.get(k), v)}  # 只留真正想改的字段
    if not clean:
        raise ValueError("建议的内容和当前标签一样，没有需要修改的地方")
    if not reason.strip():
        raise ValueError("请写明纠错理由，方便运营判断")
    s = CorrectionSuggestion(event_id=ev.id, user_id=user.id, username=user.display_name or user.username,
                             changes=clean, reason=reason.strip())
    session.add(s)
    session.flush()
    return s


def suggestion_out(s: CorrectionSuggestion) -> dict:
    ev = s.event
    return {"id": s.id, "event_id": s.event_id, "event_title": ev.title if ev else "（事件已删除）",
            "username": s.username, "reason": s.reason, "status": s.status, "created_at": s.created_at.isoformat(),
            "reviewer": s.reviewer, "reviewed_at": s.reviewed_at.isoformat() if s.reviewed_at else None,
            "review_note": s.review_note, "changes": s.changes,
            "current": event_snapshot(ev, s.changes) if ev else {}}


def review_suggestion(session: Session, s: CorrectionSuggestion, user: User, accept: bool, note: str = "") -> int:
    if s.status != "pending":
        raise ValueError("这条建议已经处理过了")
    alerts = 0
    if accept:
        changes = EventPatch.model_validate(s.changes).model_dump(exclude_unset=True)
        alerts = apply_event_changes(session, s.event, changes)
    s.status = "accepted" if accept else "rejected"
    s.reviewer, s.reviewed_at, s.review_note = user.display_name or user.username, utcnow(), note.strip()
    session.flush()
    return alerts


# ---------------------------------------------------------------- 合并 / 拆分
def _union(a: list, b: list) -> list:
    return list(dict.fromkeys([*(a or []), *(b or [])]))


def refresh_counts(session: Session, ev: Event) -> None:
    rows = session.execute(select(Article.domain, Source.credibility).outerjoin(Source, Article.source_id == Source.id)
                           .where(Article.event_id == ev.id)).all()
    domains = {r.domain for r in rows if r.domain}
    ev.article_count = len(rows)
    if ev.data_status == "live":
        ev.source_count = len(domains)
        if ev.evidence_level != "analysis_hypothesis":
            ev.evidence_level = evidence_level([r.credibility or "" for r in rows], domains)
    else:  # 样例事件的信源数来自人工核验材料，只增不减
        ev.source_count = max(ev.source_count, len(domains))


def merge_events(session: Session, target: Event, sources: list[Event]) -> Event:
    """把 sources 并入 target：报道、项目关系、提醒都转过去，标签取并集，然后删除 sources。"""
    sources = [s for s in sources if s.id != target.id]
    if not sources:
        raise ValueError("请至少选择一个要并入的其他事件")
    if any(s.kind != target.kind for s in sources):
        raise ValueError("风险事件和机会信号不能合并")
    for src in sources:
        for art in list(src.articles):
            art.event = target
        existing = {r.project_id: r for r in target.relations}
        for rel in list(src.relations):
            keep = existing.get(rel.project_id)
            if keep is None:
                rel.event = target
                existing[rel.project_id] = rel
                continue
            # 同一项目两边都有关系：人工结论优先，其次档位高的
            src_human = rel.reviewed_at is not None or rel.tier in HUMAN_TIERS
            keep_human = keep.reviewed_at is not None or keep.tier in HUMAN_TIERS
            if (src_human and not keep_human) or (src_human == keep_human and TIER_RANK.get(rel.tier, 0) > TIER_RANK.get(keep.tier, 0)):
                for field in ("tier", "basis", "questions", "missing", "relation_evidence", "disruption_evidence",
                              "reviewer", "reviewed_at", "note"):
                    setattr(keep, field, getattr(rel, field))
                keep.updated_at = utcnow()
            session.execute(update(Alert).where(Alert.relation_id == rel.id).values(relation_id=keep.id))
            src.relations.remove(rel)  # 从集合里移走即按孤儿删除，避免删除 src 时再级联删一次
        session.execute(update(Alert).where(Alert.event_id == src.id).values(event_id=target.id))
        session.execute(update(CorrectionSuggestion).where(CorrectionSuggestion.event_id == src.id)
                        .values(event_id=target.id))
        for field in ("countries", "risk_tags", "locations", "organizations", "mechanisms", "subtypes"):
            setattr(target, field, _union(getattr(target, field), getattr(src, field)))
        if SEVERITY_ORDER[src.severity] > SEVERITY_ORDER[target.severity]:
            target.severity = src.severity
        target.china_related = target.china_related or src.china_related
        target.event_date = min(target.event_date, src.event_date)
        target.last_development_at = max(target.last_development_at, src.last_development_at)
        target.first_seen_at = min(target.first_seen_at, src.first_seen_at)
        target.last_seen_at = max(target.last_seen_at, src.last_seen_at)
        if not target.attribution_note and src.attribution_note:
            target.attribution_note = src.attribution_note
        session.flush()
        session.delete(src)
    target.labels_locked = True
    session.flush()
    session.refresh(target)
    refresh_counts(session, target)
    process_events(session, {target.id: "development"})
    return target


def split_event(session: Session, ev: Event, article_ids: list[int]) -> Event:
    """把选中的报道从事件里拆出来，组成一个新事件；标签取第一篇报道自己的标签。"""
    moving = [a for a in ev.articles if a.id in set(article_ids)]
    if not moving:
        raise ValueError("请选择要拆出去的报道")
    if len(moving) == len(ev.articles):
        raise ValueError("不能把全部报道都拆走；如果整条事件都不对，请直接修正它的标签")
    moving.sort(key=lambda a: a.published_at or a.fetched_at)
    first = moving[0]
    if first.labels:
        lab = Labels.from_json(first.labels)
    else:  # 没有存储打标结果的老数据：当场用规则打一次
        source = first.source
        lab = rule_label(first.title, first.content or first.summary, first.published_at,
                         source.country_hint if source else "")
    d = lab.event_date or ev.event_date
    new = Event(kind=lab.kind, title=lab.title_zh or first.title,
                summary=lab.summary_zh or first.summary[:400], country=lab.primary_country or ev.country,
                countries=lab.countries or ev.countries, industry=lab.industry,
                segment=lab.segment, subtypes=lab.subtypes, risk_tags=lab.risk_tags, opportunity_type=lab.opportunity_type,
                locations=lab.locations, organizations=lab.organizations, mechanisms=lab.mechanisms,
                severity=lab.severity, china_related=lab.china_related, attribution_note=lab.attribution_note,
                event_date=d, last_development_at=d, first_seen_at=first.fetched_at, last_seen_at=utcnow(),
                data_status="live", labels_locked=True)
    session.add(new)
    session.flush()
    for art in moving:
        art.event = new
    ev.labels_locked = True
    session.flush()
    refresh_counts(session, ev)
    refresh_counts(session, new)
    process_events(session, {new.id: "created"})
    return new


# ---------------------------------------------------------------- 疑似重复
def duplicate_candidates(session: Session, days: int = 30, min_score: float = 0.25, limit: int = 30) -> list[dict]:
    """标题相似、日期相近、类型相同但没有合在一起的事件对，供人工判断是否合并。"""
    since = today() - timedelta(days=days)
    window = cached("cluster_window_days")
    events = session.scalars(select(Event).where(Event.event_date >= since)).all()
    toks = {e.id: tokens(e.title) for e in events}
    pairs = []
    for i, a in enumerate(events):
        for b in events[i + 1:]:
            if a.kind != b.kind or abs((a.event_date - b.event_date).days) > window:
                continue
            score = _jaccard(toks[a.id], toks[b.id])
            if score >= min_score:
                pairs.append((score, a, b))
    pairs.sort(key=lambda p: -p[0])
    brief = lambda e: {"id": e.id, "title": e.title, "country": e.country, "countries": e.countries,  # noqa: E731
                       "event_date": e.event_date.isoformat(), "article_count": e.article_count,
                       "source_count": e.source_count, "data_status": e.data_status, "severity": e.severity}
    return [{"score": round(s, 2), "a": brief(a), "b": brief(b)} for s, a, b in pairs[:limit]]
