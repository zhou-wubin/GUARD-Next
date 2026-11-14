"""事件 × 项目台账 → 关系候选。自动匹配最高只能到「待核实」（R3）。"""

import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import taxonomy as tx
from ..db import utcnow
from ..models import Event, Project, Relation
from ..rules import HUMAN_TIERS, TIER_RANK
from ..services.settings import cached

QUESTION_BY_KIND = {
    "site": "报道提到的「{hit}」是否就是 {code} 的作业地点？现场是否已受影响？",
    "route": "{code} 的运输路线「{name}」是否经过事件影响路段，并已影响通行？",
    "provider": "服务商「{name}」是否受该事件影响，并已影响对 {code} 的服务？",
    "contract": "合同对手方「{name}」是否卷入该事件，合同履约是否受影响？",
    "port": "港口「{name}」是否受该事件影响，{code} 的货物是否受阻？",
    "airport": "{code} 的航空链路（{name}）是否经过受影响环节，是否出现延误或货损？",
    "power": "供电「{name}」是否因该事件中断，{code} 是否已受影响？",
    "supplier": "供应商「{name}」是否受该事件影响，供货是否中断？",
    "water": "用水「{name}」是否受该事件影响？",
}
MISSING_BY_KIND = {
    "site": ["现场负责人确认", "停工 / 受损记录"],
    "route": ["承运商实际路线 / GPS 轨迹", "受影响路段通行状态"],
    "provider": ["服务合同或服务记录", "服务中断记录"],
    "contract": ["合同文本或对手方确认", "履约受影响记录"],
    "port": ["货物在港记录 / 提单", "港口作业中断通告"],
    "airport": ["承运商与实际航线", "延误或货损记录"],
    "power": ["供电协议 / 线路", "停电记录与时长"],
    "supplier": ["采购合同", "断供或延迟交付记录"],
    "water": ["取水许可 / 水源", "取水受限记录"],
}


def _name_in(name: str, blob: str) -> bool:
    name = tx.normalize(name).strip().lower()
    if len(name) < 2 or (len(name) < 3 and not re.search(r"[㐀-鿿]", name)):
        return False  # 太短的名字（如 A1）会大量误中
    if re.search(r"[㐀-鿿]", name):
        return name in blob
    return re.search(rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])", blob) is not None


def event_text(event: Event) -> str:
    parts = [event.title, event.summary, " ".join(event.locations or []), " ".join(event.organizations or [])]
    for art in event.articles:
        parts += [art.title, art.summary, (art.content or "")[:6000]]
    return tx.normalize(" ".join(p for p in parts if p)).lower()


def evaluate(event: Event, project: Project, blob: str, *, cross_border=None) -> dict | None:
    """返回 {tier, basis, questions, missing}；无任何关联返回 None。"""
    basis, questions, missing = [], [], []
    tier = None
    for dep in project.dependencies:
        hit = next((n for n in [dep.name, *(dep.aliases or [])] if _name_in(n, blob)), None)
        if not hit:
            continue
        tier = "pending"
        kind_zh = tx.DEPENDENCY_KIND_ZH.get(dep.kind, dep.kind)
        basis.append({"type": "dependency", "detail": f"{kind_zh}「{dep.name}」在报道中出现（命中：{hit}）"})
        template = QUESTION_BY_KIND.get(dep.kind, "「{name}」是否受该事件影响？")
        questions.append(template.format(hit=hit, code=project.code, name=dep.name))
        missing += MISSING_BY_KIND.get(dep.kind, ["关系证据", "业务受扰证据"])

    countries = event.countries or [event.country]
    same_country = project.country in countries
    same_industry = project.industry == event.industry
    # 道路、电力、用水、港口等属地依赖只看同国事件
    if cross_border is None:
        cross_border = cached("cross_border_mechanisms")
    mech_deps = [d for d in project.dependencies if d.mechanism and d.mechanism in (event.mechanisms or [])
                 and (same_country or d.mechanism in cross_border)]
    country_zh = tx.COUNTRY_ZH.get(project.country, project.country)

    if same_country and same_industry:
        basis.append({"type": "country_industry",
                      "detail": f"同国（{country_zh}）同行业（{tx.INDUSTRY_ZH.get(project.industry, project.industry)}）"})
    for dep in mech_deps:
        basis.append({"type": "mechanism",
                      "detail": f"项目依赖「{dep.name}」与事件同属{tx.MECHANISM_ZH[dep.mechanism]}机制"})

    if tier is None:
        if (same_country and same_industry) or mech_deps:
            tier = "indirect"
            questions.append(f"事件与 {project.code} 存在机制或行业相似，需确认项目实际依赖是否落在事件影响范围内。")
            missing += ["项目具体依赖与事件影响范围的对应关系", "业务受扰证据"]
        elif same_country:
            tier = "weak"
            basis.append({"type": "country", "detail": f"仅国别命中（{country_zh}）"})
            questions.append("仅同国命中，暂不需要动作；出现具体地点、路线、服务商或合同关联时再升级。")
    if tier is None:
        return None
    return {"tier": tier, "basis": basis, "questions": questions, "missing": list(dict.fromkeys(missing))}


def match_event(session: Session, event: Event) -> list[tuple[Relation, str]]:
    """返回新建或升级的关系：[(关系, created|upgraded)]。人工结论不被覆盖。"""
    if event.review_status == "rejected":
        return []
    blob = event_text(event)
    changed = []
    for project in session.scalars(select(Project)).all():
        result = evaluate(event, project, blob)
        if result is None:
            continue
        existing = session.scalar(
            select(Relation).where(Relation.event_id == event.id, Relation.project_id == project.id)
        )
        if existing is None:
            rel = Relation(event_id=event.id, project_id=project.id, **result)
            session.add(rel)
            session.flush()
            changed.append((rel, "created"))
        elif existing.tier in HUMAN_TIERS or existing.reviewed_at is not None:
            continue  # 人工降级过的关系同样不再自动升回去
        elif TIER_RANK[result["tier"]] > TIER_RANK[existing.tier]:
            for key, value in result.items():
                setattr(existing, key, value)
            existing.updated_at = utcnow()
            changed.append((existing, "upgraded"))
    return changed
