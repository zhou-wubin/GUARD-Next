"""告警生成与推送。历史背景事件不生成告警（R5）；只有已核实关系产生强提醒（R2）。"""

import logging

import httpx
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import taxonomy as tx
from ..db import utcnow
from ..models import Alert, Event, Follow, Project, Relation
from ..rules import freshness
from ..services import settings as config_store

log = logging.getLogger(__name__)

# 仅国别命中（weak）只进项目时间线，不单独发消息；国别弱提醒由「我的关注」负责，避免一条事件刷屏。
TIER_ALERT = {"direct_verified": "strong", "pending": "watch", "indirect": "watch"}
TIER_ACTION = {
    "direct_verified": "按项目应急预案处置，负责人 24 小时内反馈处置进展",
    "pending": "进入关系核验工作台补证；补齐前不派发处置指令",
    "indirect": "进入关注区，补证后再决定是否升级",
    "weak": "仅记录，不派行动",
}
FOLLOW_TYPE_ZH = {"country": "国别", "industry": "行业", "risk_tag": "风险标签", "project": "项目", "event": "事件"}


def _exists(session: Session, key: str) -> bool:
    return session.scalar(select(Alert.id).where(Alert.dedup_key == key)) is not None


def alert_for_relation(session: Session, rel: Relation) -> Alert | None:
    event, project = rel.event, rel.project
    kind = TIER_ALERT.get(rel.tier)
    if kind is None or event.review_status == "rejected" or freshness(event) == "history":
        return None
    if event.kind == "opportunity" and kind != "strong":
        kind = "opportunity"
    key = f"rel:{rel.id}:{rel.tier}"
    if _exists(session, key):
        return None
    if rel.tier == "direct_verified":
        basis = "；".join(e["detail"] for e in rel.relation_evidence or [])
        if rel.disruption_evidence:
            basis += f"；业务受扰：{rel.disruption_evidence['detail']}"
    else:
        basis = "；".join(b["detail"] for b in (rel.basis or [])[:3])
    alert = Alert(
        kind=kind,
        dedup_key=key,
        project_id=project.id,
        event_id=event.id,
        relation_id=rel.id,
        title=f"{project.code} {project.name}：{event.title}",
        body={
            "hit": f"命中项目 {project.code} {project.name}",
            "tier": f"{tx.TIER_ZH[rel.tier]}" + (f"：{basis}" if basis else ""),
            "action": TIER_ACTION[rel.tier],
        },
    )
    session.add(alert)
    session.flush()
    return alert


def _follow_label(follow: Follow) -> str:
    value = follow.target_value
    names = {"country": tx.COUNTRY_ZH, "industry": tx.INDUSTRY_ZH, "risk_tag": tx.RISK_TAG_ZH}.get(follow.target_type, {})
    return names.get(value, value)


def alerts_for_follows(session: Session, event: Event) -> list[Alert]:
    """一个事件命中多个关注时合并成一条弱提醒。"""
    if event.review_status == "rejected" or freshness(event) == "history":
        return []
    hits = []
    for follow in session.scalars(select(Follow).order_by(Follow.id)).all():
        t, v = follow.target_type, follow.target_value
        hit = (
            (t == "country" and v in (event.countries or []))
            or (t == "industry" and v == event.industry)
            or (t == "risk_tag" and v in (event.risk_tags or []))
            or (t == "event" and v == str(event.id))
        )
        if hit and not (follow.pref == "major" and event.severity != "high" and event.kind != "opportunity"):
            hits.append(f"{FOLLOW_TYPE_ZH.get(t, t)}「{_follow_label(follow)}」")
    # 同一事件只有出现新事态才再次提醒（旧闻新报不提醒）。
    key = f"follow:{event.id}:{event.last_development_at.isoformat()}"
    if not hits or _exists(session, key):
        return []
    alert = Alert(
        kind="opportunity" if event.kind == "opportunity" else "weak",
        dedup_key=key,
        event_id=event.id,
        title=event.title,
        body={
            "hit": "命中关注：" + "、".join(hits),
            "tier": "未命中项目或企业的已核实关系链",
            "action": "仅提醒，不派发处置指令",
        },
    )
    session.add(alert)
    session.flush()
    return [alert]


def webhook_payload(alert: Alert, fmt: str) -> dict:
    body = alert.body or {}
    text = (f"【GUARD·{tx.ALERT_KIND_ZH.get(alert.kind, alert.kind)}】{alert.title}\n"
            f"① {body.get('hit', '')}\n② {body.get('tier', '')}\n③ {body.get('action', '')}")
    if fmt == "feishu":
        return {"msg_type": "text", "content": {"text": text}}
    if fmt == "json":
        return {"kind": alert.kind, "title": alert.title, "body": body, "text": text}
    return {"msgtype": "text", "text": {"content": text}}  # 企业微信、钉钉通用


def push(alert: Alert, session: Session) -> bool:
    """按后台「推送渠道」配置把提醒推到 Webhook（默认只推强提醒）。未配置地址时返回 False。"""
    event = session.get(Event, alert.event_id) if alert.event_id else None
    project = session.get(Project, alert.project_id) if alert.project_id else None
    if (event and event.data_status != "live") or (project and project.data_status != "live"):
        return False
    cfg = config_store.get_all(session)
    if not cfg["webhook_url"] or alert.kind not in cfg["push_kinds"]:
        return False
    try:
        httpx.post(cfg["webhook_url"], json=webhook_payload(alert, cfg["webhook_format"]), timeout=10).raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("Webhook 推送失败：%s", exc)
        return False
    alert.pushed_at = utcnow()
    return True
