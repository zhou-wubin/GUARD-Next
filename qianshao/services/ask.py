"""Read-only local answers built from existing GUARD records."""

import re
from collections import Counter
from datetime import timedelta
from urllib.parse import urlsplit

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import taxonomy as tx
from ..models import Decision, DecisionRevision, Event, Project, Relation
from ..rules import freshness, today
from . import decisions, insights

RESULT_LIMIT = 8
QUESTION_WORDS = re.compile(
    r"请问|帮我|查一下|找一下|列出|有什么|有哪些|有没有|是什么|怎么样|是否|"
    r"最近|近期|当前|已发布|已核验|相关的|相关|的|吗|呢|多少|发生了|出现了|可以|查询|哪些|线索|资料"
)
TOPIC_WORDS = {
    "all": (),
    "risk": ("风险事件", "风险", "动态", "事件", "risk", "risks", "events", "event"),
    "opportunity": ("机会线索", "机会信号", "机会", "项目", "招标", "采购", "投标", "截止日期", "截止日", "截止",
                    "tender", "procurement"),
    "project": ("项目研判", "项目", "研判", "结论", "影响", "线索", "直接", "project", "decision"),
}


def contains(term: str, text: str) -> bool:
    term = tx.normalize(term).strip().casefold()
    if not term:
        return False
    if term.isascii():
        return re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?![a-z0-9])", text) is not None
    return term in text


def countries_in(question: str) -> list[str]:
    matches = [(name, iso) for iso, names in tx.COUNTRY_TERMS.items() for name in [iso, *names]
               if contains(name, question)]
    # Keep the longer match for names such as 南苏丹 and 苏丹.
    return sorted({iso for name, iso in matches
                   if not any(other_iso != iso and contains(name, tx.normalize(other).casefold())
                              and len(other) > len(name) for other, other_iso in matches)})


def _terms(question: str, topic: str, countries: list[str], projects: list[Project]) -> list[str]:
    text = question
    removed = [term for iso in countries for term in [iso, *tx.COUNTRY_TERMS[iso]]]
    removed += [value for p in projects for value in (p.code, p.name)]
    for term in sorted(removed, key=len, reverse=True):
        if not contains(term, question):
            continue
        needle = tx.normalize(term).casefold()
        if needle.isascii():
            text = re.sub(r"(?<![a-z0-9])" + re.escape(needle) + r"(?![a-z0-9])", " ", text)
        else:
            text = text.replace(needle, " ")
    text = re.sub(r"近\s*\d+\s*天|过去\s*\d+\s*天|本月|本周|今年|近一年", " ", text)
    for word in TOPIC_WORDS[topic]:
        text = text.replace(word, " ")
    return [t for t in re.findall(r"[a-z0-9][a-z0-9.-]*|[\u3400-\u9fff]{2,}", QUESTION_WORDS.sub(" ", text))
            if t not in {"和", "and", "in", "the", "what", "about", "show", "for"}]


def _topic(question: str, topic: str) -> str:
    if topic != "all":
        return topic
    for key, words in [
        ("opportunity", ("招标", "采购", "投标", "机会", "招商", "截止", "tender", "procurement")),
        ("project", ("项目", "研判", "结论")),
        ("risk", ("风险", "动态", "事件", "risk")),
    ]:
        if any(contains(word, question) for word in words):
            return key
    return topic


def _http(url: str) -> bool:
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    return parts.scheme in {"https", "http"} and bool(parts.hostname) and not (parts.username or parts.password)


def _event_evidence(event: Event, days: int) -> dict:
    sources = [{"title": a.title or a.domain, "url": a.url}
               for a in sorted(event.articles, key=lambda a: a.id) if _http(a.url)][:3]
    notes = [event.summary[:420]] if event.summary else []
    if event.kind == "opportunity":
        detail = insights.opportunity_detail(event)
        for key, label in [("issuer", "发起方"), ("amount", "金额"), ("deadline", "公告截止日")]:
            if detail[key]:
                notes.append(f"{label}：{detail[key]}")
        if detail["days_left"] is not None and detail["days_left"] < 0:
            notes.append("已超过记录中的截止日")
    return {
        "title": event.title, "category": "机会线索" if event.kind == "opportunity" else "风险事件",
        "date": event.event_date, "countries": insights.countries_of(event), "data_status": event.data_status,
        "freshness": freshness(event, days=days),
        "status": "官方或多源报道" if event.evidence_level == "fact" else "媒体披露",
        "summary": "。".join(note.rstrip("。") for note in notes),
        "href": f"#/events?id={event.id}", "sources": sources,
    }


def _published_evidence(session: Session, project: Project, events: list[Event], rules: dict) -> list[dict]:
    latest = (select(DecisionRevision.decision_id, func.max(DecisionRevision.number).label("number"))
              .where(DecisionRevision.action.in_(["published", "withdrawn"]))
              .group_by(DecisionRevision.decision_id).subquery())
    query = (select(Decision, DecisionRevision).join(latest, latest.c.decision_id == Decision.id)
             .join(DecisionRevision, (DecisionRevision.decision_id == Decision.id) &
                   (DecisionRevision.number == latest.c.number))
             .where(Decision.project_id == project.id, Decision.event_id.in_([event.id for event in events]),
                    DecisionRevision.action == "published")
             .order_by(DecisionRevision.created_at.desc()).limit(RESULT_LIMIT))
    results = []
    by_id = {event.id: event for event in events}
    for decision, revision in session.execute(query):
        snapshot = revision.snapshot
        if decisions.needs_review(session, decision, snapshot, rules):
            continue
        event = by_id[decision.event_id]
        review = snapshot.get("review") or {}
        if review.get("outcome") not in {"confirmed", "rejected"}:
            continue
        evidence = _event_evidence(event, rules["freshness_days"])
        evidence.update(
            category="已发布研判",
            status="人工确认直接影响" if review["outcome"] == "confirmed" else "人工排除直接影响",
            summary=(review.get("disruption") or {}).get("detail") or review.get("note", ""),
            href=f"#/decisions?id={decision.id}",
            data_status=project.data_status if project.data_status != "live" else event.data_status,
        )
        results.append(evidence)
    return results


def answer(session: Session, question: str, topic: str, days: int | None) -> dict:
    q = tx.normalize(question).casefold()
    projects = [p for p in session.scalars(select(Project).order_by(Project.id))
                if contains(p.code, q) or contains(p.name, q)]
    if topic == "all":
        topic = "project" if projects and "研判" in q else _topic(q, topic)
        if topic == "all" and projects:
            topic = "project"
    countries = countries_in(q)
    end = today()
    if days is None:
        specified = re.search(r"(?:近|过去)\s*(\d+)\s*天", q)
        if specified:
            days = max(1, min(365, int(specified[1])))
        elif "本周" in q:
            days = end.weekday() + 1
        elif "本月" in q:
            days = end.day
        elif "今年" in q:
            days = min(365, end.timetuple().tm_yday)
        else:
            days = 365 if "一年" in q else 30
    start = end - timedelta(days=days - 1)
    filters = {"topic": topic, "days": days, "from": start, "to": end, "countries": countries}
    scope = f"近 {days} 天" + (" · " + "、".join(tx.COUNTRY_ZH[c] for c in countries) if countries else "")
    if topic == "project" and len(projects) != 1:
        return {"scope": scope, "filters": filters, "answer": "请在问题里写一个项目编号或台账中的完整名称，例如「A1 项目有哪些已发布研判？」。",
                "evidence": []}
    project = projects[0] if topic == "project" else None
    if project is not None:
        scope += f" · {project.code} {project.name}"
    terms = _terms(q, topic, countries, projects)
    rules = decisions.policy(session)
    query = (select(Event).where(Event.last_development_at >= start, Event.event_date <= end,
                                Event.review_status != "rejected").order_by(Event.last_development_at.desc(), Event.id.desc()))
    if topic in {"risk", "opportunity"}:
        query = query.where(Event.kind == topic)
    if project is not None:
        associated = select(Relation.event_id).where(Relation.project_id == project.id, Relation.tier != "rejected")
        decided = select(Decision.event_id).where(Decision.project_id == project.id)
        query = query.where(Event.id.in_(associated) | Event.id.in_(decided))
    procurement = topic == "opportunity" and any(contains(word, q) for word in ("招标", "采购", "投标", "tender", "procurement"))
    deadline = topic == "opportunity" and "截止" in q
    if procurement or deadline:
        query = query.options(selectinload(Event.articles))
    candidates = [event for event in session.scalars(query)
                  if not countries or set(countries).intersection(insights.countries_of(event))]
    if topic == "all" and not countries and not terms:
        return {"scope": scope, "filters": filters, "answer": "请补充国家、项目编号或具体主题，例如「肯尼亚近 30 天有哪些风险？」。",
                "evidence": []}
    if terms:
        ranked = []
        for event in candidates:
            haystack = tx.normalize(" ".join([event.title, event.summary, *event.locations, *event.organizations,
                                              *(tx.RISK_TAG_ZH.get(t, t) for t in event.risk_tags)])).casefold()
            score = sum(2 if contains(term, tx.normalize(event.title).casefold()) else int(contains(term, haystack))
                        for term in terms)
            if score:
                ranked.append((score, event))
        candidates = [event for _, event in sorted(ranked, key=lambda pair: pair[0], reverse=True)]
    events = candidates
    if procurement or deadline:
        details = {e.id: insights.opportunity_detail(e) for e in events}
        if procurement:
            events = [e for e in events if insights.is_procurement(e, details[e.id])]
        if deadline:
            events = sorted((e for e in events if details[e.id]["days_left"] is not None and details[e.id]["days_left"] >= 0),
                            key=lambda e: details[e.id]["deadline"])
    if project is not None:
        evidence = _published_evidence(session, project, events, rules)
        confirmed = sum(row["status"] == "人工确认直接影响" for row in evidence)
        summary = f"下方列出 {len(evidence)} 条有效的已发布研判，其中 {confirmed} 条确认直接影响。" if evidence else "这个范围内没有找到有效的已发布研判。"
        published_titles = {row["title"] for row in evidence}
        relations = session.scalars(select(Relation).where(Relation.project_id == project.id,
                                                           Relation.event_id.in_([e.id for e in events]),
                                                           Relation.tier.in_(["pending", "indirect", "weak", "direct_verified"])))
        related = {r.event_id: r for r in relations}
        for event in events:
            if len(evidence) >= RESULT_LIMIT:
                break
            if event.id not in related or event.title in published_titles:
                continue
            item = _event_evidence(event, rules["freshness_days"])
            item.update(category="项目线索", status="关联线索，需查证",
                        data_status=project.data_status if project.data_status != "live" else event.data_status)
            evidence.append(item)
        if any(row["category"] == "项目线索" for row in evidence):
            summary += "下方另列项目关联线索，可点回事件核实。"
    else:
        evidence = [_event_evidence(event, rules["freshness_days"]) for event in events[:RESULT_LIMIT]]
        label = {"risk": "风险事件", "opportunity": "机会线索"}.get(topic, "相关记录")
        summary = f"本地库找到 {len(events)} 条{label}。" if events else "这个范围内没有找到匹配的记录。可以换个关键词或扩大时间范围。"
        if topic == "risk" and events:
            tags = Counter(tx.RISK_TAG_ZH[tag] for event in events for tag in event.risk_tags if tag in tx.RISK_TAG_ZH)
            if tags:
                summary += "这些记录常见的风险标签有" + "、".join(f"{tag}（{n} 条）" for tag, n in tags.most_common(3)) + "。"
        if len(events) > RESULT_LIMIT:
            summary += f"下方展示 {RESULT_LIMIT} 条。"
    return {"scope": scope, "filters": filters, "answer": summary, "evidence": evidence}
