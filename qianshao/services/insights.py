"""Guard Atlas 国别洞察 + Guard Radar 机会雷达：只读汇总。

全部从已有的事件、项目、信源算出来，不额外调用大模型。打分规则写死在这里并原样展示给用户，
保证每个等级都说得清来由（Guard Trust）：
- 风险热度 = 高风险 × 3 + 中风险 × 2 + 关注 × 1（所选时间段内的风险事件）。
- 机会匹配：同国同行业有在管项目 → 高匹配；同国或同行业 → 可关注；都不沾 → 拓展线索。
  匹配只说明「值得看」，不等于机会成立，仍要人去核实（产品铁律：接近 ≠ 证据）。
- 范围：默认看全部 54 国，scope=focus 时看湖南重点国。
"""

from collections import Counter
from datetime import date, timedelta
import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from .. import focus
from .. import taxonomy as tx
from ..country_profiles import REGION_ZH, profile
from ..models import Article, Event, Follow, KnowledgeClause, Project, Relation, Source
from ..rules import freshness, today
from . import legal_catalog

WINDOWS = (30, 90, 365)
SEVERITY_WEIGHT = {"high": 3, "medium": 2, "watch": 1}
HEAT_LEVELS = ((9, "high"), (4, "medium"), (1, "low"))
MATCH_RANK = {"high": 2, "medium": 1, "low": 0}
HEAT_RULE = "风险热度 = 高风险 × 3 + 中风险 × 2 + 关注 × 1；≥ 9 为高，≥ 4 为中，其余为低"
OPP_KEYS = ("issuer", "amount", "deadline", "stage")


def window(days: int) -> int:
    return days if days in WINDOWS else 30


def _since(days: int) -> date:
    return today() - timedelta(days=days - 1)


def countries_of(ev: Event) -> list[str]:
    return [c for c in (ev.countries or [ev.country]) if c in tx.COUNTRY_ZH]


def _is_country_name(name: str) -> bool:
    """大模型偶尔把国家名也写进地点（如 Kenya、Uganda），热点地点里去掉，只留城市、园区、路线。"""
    names = {t.lower().rstrip("*") for terms in tx.COUNTRY_TERMS.values() for t in terms}
    return name.lower() in names or name in tx.COUNTRY_ZH


def heat(risks: list[Event]) -> dict:
    score = sum(SEVERITY_WEIGHT.get(e.severity, 1) for e in risks)
    level = next((name for floor, name in HEAT_LEVELS if score >= floor), "none")
    return {"score": score, "level": level}


def _events_since(session: Session, days: int) -> list[Event]:
    query = select(Event).where(Event.event_date >= _since(days)).order_by(Event.event_date.desc(), Event.id.desc())
    return list(session.scalars(query).all())


def _split_periods(session: Session, days: int) -> tuple[list[Event], list[Event]]:
    """本周期和紧挨着的上一周期（同样长度），用来算「比上一周期」的增减。"""
    since = _since(days)
    query = select(Event).where(Event.event_date >= since - timedelta(days=days)) \
        .order_by(Event.event_date.desc(), Event.id.desc())
    events = session.scalars(query).all()
    return [e for e in events if e.event_date >= since], [e for e in events if e.event_date < since]


def comparable(session: Session, days: int) -> bool:
    """上一周期是否完整采集过。刚开始采集时上一周期几乎没数据，硬比会得出「暴增」的错误结论。"""
    first = session.scalar(select(func.min(Article.fetched_at)))
    return first is not None and first.date() <= _since(days) - timedelta(days=days)


def opportunity_detail(ev: Event) -> dict:
    """机会要素按文章汇总：每项取最新一篇里有值的；截止日期另算还剩几天。"""
    out: dict = {k: "" for k in OPP_KEYS}
    for a in sorted(ev.articles, key=lambda a: a.published_at or a.fetched_at, reverse=True):
        labels = a.labels or {}
        for k in OPP_KEYS:
            out[k] = out[k] or labels.get(f"opp_{k}") or ""
    try:
        out["days_left"] = (date.fromisoformat(out["deadline"]) - today()).days if out["deadline"] else None
    except ValueError:
        out["deadline"], out["days_left"] = "", None
    return out


PROCUREMENT = re.compile(
    r"招标|采购公告|采购通知|采购计划|投标|资格预审|征求意向|中标|授标|"
    r"\b(?:tenders?|procurement|bids?|contract award|request for proposals?)\b", re.I,
)


def is_procurement(event: Event, detail: dict) -> bool:
    return detail["stage"] == "tendering" or bool(PROCUREMENT.search(event.title + " " + event.summary))


def _followed_countries(session: Session) -> set[str]:
    return set(session.scalars(select(Follow.target_value).where(Follow.target_type == "country")).all())


def _project_exposure(p: Project) -> dict:
    current = [r for r in p.relations if freshness(r.event) == "current"]
    return {"id": p.id, "code": p.code, "name": p.name, "industry": p.industry, "status": p.status,
            "pending": sum(r.tier == "pending" for r in current),
            "direct": sum(r.tier == "direct_verified" for r in current),
            "indirect": sum(r.tier == "indirect" for r in current)}


def _projects(session: Session) -> list[Project]:
    query = select(Project).options(selectinload(Project.relations).selectinload(Relation.event))
    return list(session.scalars(query).all())


# ---------------------------------------------------------------- Guard Atlas
def _in_scope(ev: Event, scope: str) -> bool:
    return scope == "all" or any(focus.is_focus_country(c) for c in countries_of(ev))


def country_overview(session: Session, days: int, scope: str = "all") -> dict:
    days = window(days)
    scope = "focus" if scope == "focus" else "all"
    events, previous = _split_periods(session, days)
    projects = _projects(session)
    local_sources = Counter(s.country_hint for s in session.scalars(select(Source).where(Source.enabled)).all()
                            if s.country_hint)
    followed = _followed_countries(session)

    by_country: dict[str, dict] = {iso: {"risks": [], "opportunities": [], "projects": [], "prev": 0} for iso in tx.COUNTRY_ZH}
    for ev in events:
        for iso in countries_of(ev):
            by_country[iso]["opportunities" if ev.kind == "opportunity" else "risks"].append(ev)
    for ev in previous:
        if ev.kind != "opportunity":
            for iso in countries_of(ev):
                by_country[iso]["prev"] += 1
    for p in projects:
        if p.country in by_country:
            by_country[p.country]["projects"].append(_project_exposure(p))

    rows = []
    for iso, r in by_country.items():
        risks, opps = r["risks"], r["opportunities"]
        dates = [e.event_date for e in risks + opps]
        info = profile(iso) or {}
        active = bool(risks or opps)
        rows.append({
            "country": iso, "name": tx.COUNTRY_ZH[iso], "region": info.get("region", ""),
            "risk": len(risks), "risk_prev": r["prev"], "opportunity": len(opps), "heat": heat(risks),
            "severity": {s: sum(e.severity == s for e in risks) for s in SEVERITY_WEIGHT},
            "top_tags": Counter(t for e in risks for t in e.risk_tags).most_common(3),
            "china_related": sum(e.china_related for e in risks + opps),
            "projects": len(r["projects"]), "pending": sum(p["pending"] for p in r["projects"]),
            "direct": sum(p["direct"] for p in r["projects"]),
            "local_sources": local_sources.get(iso, 0),
            # 有项目或有动态、却没有一个当地信源：最容易漏掉地方新闻
            "coverage_gap": local_sources.get(iso, 0) == 0 and (bool(r["projects"]) or active),
            "last_event": max(dates).isoformat() if dates else None,
            "active": active, "followed": iso in followed, "focus": focus.is_focus_country(iso),
        })
    if scope == "focus":
        rows = [x for x in rows if x["focus"]]
    events = [e for e in events if _in_scope(e, scope)]
    previous = [e for e in previous if _in_scope(e, scope)]
    # 有在管项目的国家排前面，其次有动态的按风险热度，没动态的排最后
    rows.sort(key=lambda x: (-(x["projects"] > 0), -x["active"], -x["heat"]["score"], -x["opportunity"], x["region"], x["name"]))
    risk_events = [e for e in events if e.kind != "opportunity" and countries_of(e)]
    return {
        "days": days,
        "scope": scope,
        "focus_total": len(focus.FOCUS_COUNTRIES),
        "rule": HEAT_RULE,
        "regions": REGION_ZH,
        "comparable": comparable(session, days),
        "totals": {"countries": len(rows), "active": sum(x["active"] for x in rows), "risk": len(risk_events),
                   "risk_prev": sum(1 for e in previous if e.kind != "opportunity" and countries_of(e)),
                   "opportunity": sum(1 for e in events if e.kind == "opportunity" and countries_of(e)),
                   "high": sum(e.severity == "high" for e in risk_events),
                   "project_countries": sum(1 for x in rows if x["projects"]),
                   "coverage_gaps": sum(x["coverage_gap"] for x in rows)},
        "countries": rows,
    }


def _buckets(days: int) -> list[tuple[date, date, str]]:
    """30 天按天、90 天按周、365 天按月切片；返回 (起, 止, 横轴标签)。"""
    end = today()
    if days == 30:
        return [(d, d, d.strftime("%m-%d")) for d in (end - timedelta(days=i) for i in range(29, -1, -1))]
    if days == 90:
        out = []
        for i in range(12, -1, -1):
            stop = end - timedelta(days=7 * i)
            out.append((stop - timedelta(days=6), stop, (stop - timedelta(days=6)).strftime("%m-%d")))
        return out
    out = []
    y, m = end.year, end.month
    for _ in range(12):
        start = date(y, m, 1)
        stop = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1))
        out.append((start, min(stop, end), f"{start.month}月"))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out[::-1]


def _summary(name: str, days: int, risks: list[Event], prev_risks: int | None, opps: list[Event],
             projects: list[dict], china: int) -> str:
    """态势摘要：全部由统计数字拼出来，不让模型自由发挥。"""
    parts = []
    if risks:
        tags = Counter(t for e in risks for t in e.risk_tags).most_common(2)
        main = f"，以{'、'.join(f'{tx.RISK_TAG_ZH.get(t, t)}（{n}）' for t, n in tags)}为主" if tags else ""
        high = sum(e.severity == "high" for e in risks)
        text = f"近 {days} 天{name}有 {len(risks)} 个风险事件（高风险 {high} 个）{main}"
        if prev_risks is not None:  # 上一周期没采全时不比
            delta = len(risks) - prev_risks
            text += "，与上一周期持平" if delta == 0 else f"，比上一周期{'增加' if delta > 0 else '减少'} {abs(delta)} 个"
        parts.append(text)
    else:
        parts.append(f"近 {days} 天没有采集到{name}的风险事件" + (f"（上一周期 {prev_risks} 个）" if prev_risks else ""))
    parts.append(f"机会信号 {len(opps)} 条" if opps else "没有机会信号")
    if china:
        parts.append(f"涉中资的事件 {china} 个")
    if projects:
        pending = sum(p["pending"] for p in projects)
        parts.append(f"{len(projects)} 个在管项目，" + (f"{pending} 条关系待核实" if pending else "暂无待核实的关系"))
    else:
        parts.append("尚无在管项目")
    return "；".join(parts) + "。"


def _focus_breakdown(events: list[Event]) -> list[dict]:
    """6 大产业各自的风险数、机会数，顺序与架构图一致；没有事件的产业也列出来，方便看出空白。"""
    keys = [focus.event_focus_industry(e) for e in events]
    return [{"key": k, "name": zh,
             "risk": sum(fk == k and e.kind != "opportunity" for fk, e in zip(keys, events)),
             "opportunity": sum(fk == k and e.kind == "opportunity" for fk, e in zip(keys, events))}
            for k, zh in focus.FOCUS_INDUSTRIES.items()]


def country_detail(session: Session, iso: str, days: int) -> dict:
    if iso not in tx.COUNTRY_ZH:
        raise KeyError(iso)
    days = window(days)
    current, previous = _split_periods(session, days)
    events = [e for e in current if iso in countries_of(e)]
    risks = [e for e in events if e.kind != "opportunity"]
    opps = [e for e in events if e.kind == "opportunity"]
    prev = [e for e in previous if iso in countries_of(e)]
    prev_risks = sum(e.kind != "opportunity" for e in prev)
    series = [{"day": start.isoformat(), "label": label,
               "range": start.isoformat() if start == stop else f"{start.isoformat()} 至 {stop.isoformat()}",
               "risk": sum(start <= e.event_date <= stop for e in risks),
               "opportunity": sum(start <= e.event_date <= stop for e in opps)}
              for start, stop, label in _buckets(days)]
    sources = session.scalars(select(Source).where(Source.country_hint == iso).order_by(Source.name)).all()
    projects = [_project_exposure(p) for p in _projects(session) if p.country == iso]
    china = [e for e in events if e.china_related]
    can_compare = comparable(session, days)
    severity_rank = {"high": 0, "medium": 1, "watch": 2}
    public_knowledge = session.scalar(select(func.count()).select_from(KnowledgeClause).where(
        KnowledgeClause.country == iso, KnowledgeClause.active.is_(True), KnowledgeClause.source_type == "official",
    ))
    return {
        "country": iso, "name": tx.COUNTRY_ZH[iso], "days": days,
        "profile": profile(iso),
        "knowledge": {**legal_catalog.coverage(iso), "public_clauses": public_knowledge,
                      "links": legal_catalog.country_sources(iso)},
        "heat": heat(risks),
        "rule": HEAT_RULE,
        "summary": _summary(tx.COUNTRY_ZH[iso], days, risks, prev_risks if can_compare else None, opps, projects, len(china)),
        "comparable": can_compare,
        "totals": {"risk": len(risks), "risk_prev": prev_risks, "opportunity": len(opps),
                   "opportunity_prev": sum(e.kind == "opportunity" for e in prev),
                   "severity": {s: sum(e.severity == s for e in risks) for s in SEVERITY_WEIGHT},
                   "china_related": len(china),
                   "multi_source": sum(e.source_count >= 2 for e in events)},
        "series": series,
        "risk_tags": Counter(t for e in risks for t in e.risk_tags).most_common(),
        "industries": Counter(e.industry for e in events).most_common(),
        "focus": focus.is_focus_country(iso),
        "focus_industries": _focus_breakdown(events),
        # 不属于 6 大产业的事件（安全、公共卫生、油气、基建等），按原行业列出
        "other_industries": Counter(e.industry for e in events if not focus.event_focus_industry(e)).most_common(),
        "places": [(tx.PLACE_ZH.get(p, p), n) for p, n in Counter(
            p for e in events for p in e.locations if not _is_country_name(p)).most_common(8)],
        "organizations": Counter(o for e in events for o in e.organizations).most_common(8),
        "projects": projects,
        "sources": [{"id": s.id, "name": s.name, "language": s.language, "credibility": s.credibility,
                     "enabled": s.enabled, "last_status": s.last_status,
                     "last_fetched_at": s.last_fetched_at.isoformat() if s.last_fetched_at else None}
                    for s in sources],
        # 先看严重的，再看新的
        "risks": sorted(risks, key=lambda e: (severity_rank.get(e.severity, 3), -e.event_date.toordinal()))[:10],
        "opportunities": opps[:8],
        "china_events": china[:8],
        "followed": iso in _followed_countries(session),
    }


# ---------------------------------------------------------------- Guard Radar
def match(ev: Event, projects: list[Project]) -> dict:
    cs = countries_of(ev)
    same_pair = [p for p in projects if p.country in cs and p.industry == ev.industry]
    same_country = [p for p in projects if p.country in cs]
    same_industry = [p for p in projects if ev.industry != "other" and p.industry == ev.industry]
    reasons = []
    if same_pair:
        level = "high"
        reasons.append(f"与 {'、'.join(p.code for p in same_pair)} 同国同行业")
    elif same_country or same_industry:
        level = "medium"
        if same_country:
            reasons.append(f"{tx.COUNTRY_ZH.get(same_country[0].country, '')}有在管项目 {'、'.join(p.code for p in same_country)}")
        if same_industry:
            reasons.append(f"与 {'、'.join(p.code for p in same_industry)} 同属{tx.INDUSTRY_ZH.get(ev.industry, ev.industry)}")
    else:
        level = "low"
        reasons.append("所在国家和行业都没有在管项目，可作拓展线索")
    signals = []
    if ev.china_related:
        signals.append("涉中资")
    if ev.source_count >= 2:
        signals.append(f"{ev.source_count} 个信源")
    if ev.evidence_level == "fact":
        signals.append("官方 / 多信源确认")
    return {"level": level, "reasons": reasons, "signals": signals,
            "projects": [p.code for p in (same_pair or same_country or same_industry)]}


def opportunity_radar(session: Session, days: int, country: str | None = None, industry: str | None = None,
                      otype: str | None = None, mine: bool = False, stage: str | None = None,
                      scope: str = "all", view: str = "all", q: str | None = None) -> dict:
    days = window(days)
    # 指定了国家就按国家筛，不再受重点范围限制（从非重点国的详情页跳过来时不会是空的）
    scope = "focus" if scope == "focus" and not country else "all"
    projects = _projects(session)
    everything = [(ev, match(ev, projects), opportunity_detail(ev)) for ev in _events_since(session, days)
                  if ev.kind == "opportunity" and ev.review_status != "rejected" and countries_of(ev) and _in_scope(ev, scope)]
    if view == "procurement":
        everything = [row for row in everything if is_procurement(row[0], row[2])]
    if view == "deadlines":
        everything = [row for row in everything if row[2]["days_left"] is not None and row[2]["days_left"] >= 0]
    scored = [(ev, m, d) for ev, m, d in everything
              if (not country or country in countries_of(ev)) and (not industry or ev.industry == industry)
              and (not otype or ev.opportunity_type == otype) and (not mine or m["level"] != "low")
              and (not stage or d["stage"] == stage)]

    terms = (q or "").casefold().split()
    if terms:
        def matches_query(row):
            ev, _, detail = row
            codes = countries_of(ev)
            fields = [ev.title, ev.summary, detail.get("issuer"), detail.get("amount"),
                      detail.get("stage"), ev.industry, tx.INDUSTRY_ZH.get(ev.industry),
                      *codes, *(tx.COUNTRY_ZH.get(code) for code in codes)]
            text = " ".join(str(value) for value in fields if value).casefold()
            return all(term in text for term in terms)

        scored = [row for row in scored if matches_query(row)]

    def deadline_key(d: dict) -> int:  # 还没截止的按剩余天数排，没写或已截止的排后面
        return d["days_left"] if d["days_left"] is not None and d["days_left"] >= 0 else 10_000

    scored.sort(key=lambda x: (-MATCH_RANK[x[1]["level"]], deadline_key(x[2]), -len(x[1]["signals"]),
                               -x[0].event_date.toordinal()))
    if view == "deadlines":
        scored.sort(key=lambda row: row[2]["deadline"])
    open_deadlines = [d for _, _, d in everything if d["days_left"] is not None and d["days_left"] >= 0]
    return {
        "days": days,
        "scope": scope,
        "rule": "同国同行业有在管项目为高匹配；同国或同行业为可关注；其余为拓展线索。匹配只说明值得看，机会是否成立仍需核实。",
        "totals": {"all": len(everything), "shown": len(scored),
                   "high": sum(m["level"] == "high" for _, m, _ in everything),
                   "medium": sum(m["level"] == "medium" for _, m, _ in everything),
                   "countries": len({c for ev, _, _ in everything for c in countries_of(ev)}),
                   "open_deadlines": len(open_deadlines),
                   "due_soon": sum(d["days_left"] <= 30 for d in open_deadlines),
                   "with_amount": sum(bool(d["amount"]) for _, _, d in everything)},
        "by_type": Counter(ev.opportunity_type or "other" for ev, _, _ in scored).most_common(),
        "by_country": Counter(c for ev, _, _ in scored for c in countries_of(ev)).most_common(),
        "by_stage": Counter(d["stage"] or "unknown" for _, _, d in scored).most_common(),
        "items": scored,
    }
