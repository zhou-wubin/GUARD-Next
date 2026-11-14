"""产品铁律（PRD 第 3 节）。改这里之前先改 PRD。"""

from datetime import date

from .db import utcnow

# R2 / R4：能计入升级条件的关系证据类型。proximity（空间相近）只能提出问题。
RELATION_EVIDENCE_KINDS = {"location", "route", "provider", "contract"}

# 自动匹配只会往高档走；人工给出的结论（已核实 / 驳回）不被自动结果覆盖（R3）。
TIER_RANK = {"weak": 1, "indirect": 2, "pending": 3, "direct_verified": 4}
HUMAN_TIERS = {"direct_verified", "rejected"}
AUTO_TIERS = {"pending", "indirect", "weak"}


def today() -> date:
    return utcnow().date()


def freshness(event, on: date | None = None, days: int | None = None) -> str:
    """R5：事件日期与最近新事态都超过阈值天数 → 历史背景。"""
    on = on or today()
    if days is None:
        from .services.settings import cached  # 延迟导入，避免与设置模块循环引用

        days = cached("freshness_days")
    latest = max(event.event_date, event.last_development_at or event.event_date)
    return "current" if (on - latest).days <= days else "history"


def evidence_level(credibilities: list[str], domains: set[str]) -> str:
    """R7：有官方来源或 ≥2 个独立域名 → 事实；否则单一媒体披露。"""
    if "official" in credibilities or len(domains) >= 2:
        return "fact"
    return "media_disclosure"


def upgrade_blockers(relation_evidence: list[dict], disruption_evidence: dict | None) -> list[str]:
    """R2：返回升级为「已核实直接影响」还缺什么；空列表表示可以升级。"""
    missing = []
    qualifying = [
        e for e in relation_evidence
        if e.get("kind") in RELATION_EVIDENCE_KINDS and (e.get("detail") or "").strip()
    ]
    if not qualifying:
        missing.append("至少一项关系证据（具体地点 / 路线 / 服务商 / 合同关系）；空间相近不计入")
    if not disruption_evidence or not (disruption_evidence.get("detail") or "").strip():
        missing.append("业务确实受扰的证据")
    return missing
