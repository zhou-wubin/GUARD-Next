"""文章 → 事件。多篇报道聚成一个事件，统计独立信源数，判断是否出现新事态。"""

import re
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import Article, Event, Source
from ..rules import evidence_level, today
from ..services.settings import cached
from .. import taxonomy as tx
from ..taxonomy import normalize
from .labeler import SEVERITY_ORDER, Labels

_STOP = {
    "the", "and", "for", "with", "from", "after", "over", "into", "that", "this", "has", "have", "are", "was",
    "were", "will", "its", "his", "her", "their", "says", "said", "amid", "new", "des", "les", "une", "dans",
    "pour", "sur", "par", "avec", "est", "aux", "qui",
}


def tokens(text: str) -> set[str]:
    text = normalize(text or "").lower()
    words = {w for w in re.findall(r"[a-z][a-z'-]{2,}", text) if w not in _STOP}
    bigrams = {run[i:i + 2] for run in re.findall(r"[㐀-鿿]+", text) for i in range(len(run) - 1)}
    return words | bigrams


def _jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _overlap(a: set, b: set) -> float:
    return len(a & b) / min(len(a), len(b)) if a and b else 0.0


def _lower(items) -> set[str]:
    return {i.lower() for i in items or [] if i}


_country_names: dict = {"version": None, "names": set()}


def _places(items) -> set[str]:
    """地点去掉单纯的国家名：国家已经单独比较，留着会让「都提到肯尼亚」的两件事看起来很像。"""
    if _country_names["version"] != tx.VERSION:  # 后台改了国名写法后重算
        _country_names.update(version=tx.VERSION, names={normalize(t).lower() for terms in tx.COUNTRY_TERMS.values()
                                                          for t in terms})
    return {p for p in (normalize(i).strip().lower() for i in items or [] if i) if p not in _country_names["names"]}


def _orgs(names) -> set[str]:
    """机构名归一：词典里有的统一成同一个键，英 / 法 / 中文写法都能对上。"""
    out = set()
    for name in names or []:
        hits = tx.ORGS.find(name)
        out.add((hits[0] if hits else name.strip()).lower())
    return out


def similarity(event: Event, title: str, labels: Labels, same_country: bool = True) -> float:
    title_toks = tokens(title) | tokens(labels.title_zh)
    title_sim = max(
        [_jaccard(tokens(event.title), title_toks)]
        + [_jaccard(tokens(a.title), title_toks) for a in event.articles[:20]]
    )
    shared_orgs = _orgs(event.organizations) & _orgs(labels.organizations)
    if not same_country:
        # 泛非事件各家媒体常把主国家写成本国。跨国只在标题高度相似、或主体机构相同且标题较相似时合并，
        # 避免把「同一机构在两国各做一件事」（如开发银行分别放贷）误合成一个事件
        if title_sim < cached("cross_border_title") and not (shared_orgs and title_sim >= cached("cross_border_title_with_org")):
            return 0.0
    elif title_sim < 0.08:
        # 标题几乎没有交集就是两件事，即使提到同一个机构（如同一国疾控中心分别通报不同病例）
        return 0.0
    entities = _overlap(_places(event.locations) | _orgs(event.organizations),
                        _places(labels.locations) | _orgs(labels.organizations))
    tags = _overlap(set(event.risk_tags or [event.opportunity_type]), set(labels.risk_tags or [labels.opportunity_type]))
    return 0.45 * title_sim + 0.35 * entities + 0.2 * tags


def _union(a: list, b: list) -> list:
    return list(dict.fromkeys([*(a or []), *(b or [])]))


def assign(session: Session, article: Article, labels: Labels, source: Source | None) -> tuple[Event, str]:
    """把文章归入事件，返回 (事件, 变化类型)。变化类型：created / development / mention。"""
    d = labels.event_date or today()
    best, best_score = None, 0.0
    if labels.source_ref:
        # 采购公告：同一项目下的不同标段标题几乎一样，不能按相似度合并；只有公告编号相同（修订、授标）才归入同一事件
        best = session.scalar(
            select(Event).join(Article, Article.event_id == Event.id)
            .where(Article.id != article.id, Article.labels["source_ref"].as_string() == labels.source_ref)
            .limit(1)
        )
        best_score = 1.0 if best is not None else 0.0
    else:
        candidates = session.scalars(
            select(Event).where(
                Event.kind == labels.kind,
                Event.event_date >= d - timedelta(days=cached("cluster_window_days")),
                Event.event_date <= d + timedelta(days=cached("cluster_window_days")),
            )
        ).all()
        for event in candidates:
            if any((a.labels or {}).get("source_ref") for a in event.articles[:1]):
                continue  # 新闻不并进采购公告事件
            same_country = bool(set(event.countries) & set(labels.countries))
            score = similarity(event, article.title, labels, same_country)
            if score > best_score:
                best, best_score = event, score

    now = utcnow()
    if best is not None and best_score >= cached("cluster_threshold"):
        article.event = best
        session.flush()
        return best, _absorb(session, best, labels, now)

    event = Event(
        kind=labels.kind,
        title=labels.title_zh or article.title,
        summary=labels.summary_zh or article.summary[:400],
        country=labels.primary_country,
        countries=labels.countries,
        industry=labels.industry,
        segment=labels.segment,
        subtypes=labels.subtypes,
        risk_tags=labels.risk_tags,
        opportunity_type=labels.opportunity_type,
        locations=labels.locations,
        organizations=labels.organizations,
        mechanisms=labels.mechanisms,
        severity=labels.severity,
        china_related=labels.china_related,
        attribution_note=labels.attribution_note,
        evidence_level=evidence_level([source.credibility if source else ""], {article.domain}),
        event_date=d,
        last_development_at=d,
        first_seen_at=now,
        last_seen_at=now,
        source_count=1,
        article_count=1,
        data_status="live",
    )
    session.add(event)
    article.event = event
    session.flush()
    return event, "created"


def _absorb(session: Session, event: Event, labels: Labels, now) -> str:
    rows = session.execute(
        select(Article.domain, Source.credibility)
        .outerjoin(Source, Article.source_id == Source.id)
        .where(Article.event_id == event.id)
    ).all()
    domains = {r.domain for r in rows if r.domain}
    event.article_count = len(rows)
    event.source_count = max(len(domains), event.source_count if event.data_status != "live" else 0)
    event.last_seen_at = now

    if not event.labels_locked:
        event.countries = _union(event.countries, labels.countries)
        event.risk_tags = _union(event.risk_tags, labels.risk_tags)
        event.locations = _union(event.locations, labels.locations)
        event.organizations = _union(event.organizations, labels.organizations)
        event.mechanisms = _union(event.mechanisms, labels.mechanisms)
        event.subtypes = _union(event.subtypes, labels.subtypes)
        event.china_related = event.china_related or labels.china_related
        if SEVERITY_ORDER[labels.severity] > SEVERITY_ORDER[event.severity]:
            event.severity = labels.severity
        if event.industry == "other" and labels.industry != "other":
            event.industry, event.segment = labels.industry, labels.segment
        if event.evidence_level != "analysis_hypothesis":
            event.evidence_level = evidence_level([r.credibility or "" for r in rows], domains)
        if not event.attribution_note and labels.attribution_note:
            event.attribution_note = labels.attribution_note

    # R6：只有报道里的事件日期晚于上一次新事态 1 天以上，才算新事态；旧闻新报只增加报道数。
    if labels.event_date and labels.event_date > event.last_development_at + timedelta(days=1):
        event.last_development_at = labels.event_date
        return "development"
    return "mention"
