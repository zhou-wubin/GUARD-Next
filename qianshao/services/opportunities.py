"""给已入库的机会信号补「机会要素」：发起方、金额、截止日期、阶段，顺带按新的机会类型重判。

只重新调用大模型标注机会类事件下的文章，不重建事件和关系，费用很小（几十篇）。
大模型这次判成「不是机会」的文章不改，只在结果里列出来，留给人工在事件库里看；
人工锁定过标签的事件只补要素，不改它的机会类型。
"""

from collections import Counter

from sqlalchemy import select

from .. import db
from ..models import Event
from ..pipeline.labeler import Labels
from ..pipeline.runner import _make_labeler
from .relabel import COST_PER_LLM_CALL, _rule

OPP_FIELDS = ("opp_issuer", "opp_amount", "opp_deadline", "opp_stage")


def refresh(dry_run: bool = False) -> dict:
    with db.SessionLocal() as session:
        events = session.scalars(select(Event).where(Event.kind == "opportunity").order_by(Event.id)).all()
        # 世界银行公告等结构化信源的机会要素来自接口，不让大模型从正文里重新猜
        articles = [a for ev in events for a in ev.articles if not (a.labels or {}).get("preset")]
        plan = {"events": len(events), "articles": len(articles),
                "estimated_cost_usd": round(len(articles) * COST_PER_LLM_CALL, 3)}
        if dry_run:
            return plan
        errors: list[dict] = []
        labeler = _make_labeler(errors, session)
        if labeler is None:
            raise RuntimeError("大模型打标未就绪：" + "；".join(e["error"] for e in errors) if errors
                               else "大模型打标未开启")

        stats = {"llm_calls": 0, "llm_failed": 0, "with_details": 0, "type_changed": 0, "not_opportunity": []}
        # 先把模型结果全部拿回来再统一写库：循环里有未提交的写入时，记用量的独立会话会被 SQLite 锁住
        updates: dict[int, dict] = {}
        for art in articles:
            base = Labels.from_json(art.labels) if art.labels else _rule(art)
            new = labeler.label(title=art.title, body=art.content or "", source_name=art.source.name if art.source else art.domain,
                                published_at=art.published_at, base=base)
            stats["llm_calls"] += 1
            if new is None:
                stats["llm_failed"] += 1
                continue
            if new.kind != "opportunity":
                stats["not_opportunity"].append({"event_id": art.event_id, "title": art.title})
                continue
            details = {k: getattr(new, k) for k in OPP_FIELDS}
            stats["with_details"] += any(details.values())
            updates[art.id] = details | {"opportunity_type": new.opportunity_type or base.opportunity_type}

        for art in articles:
            if art.id in updates:  # 整体换成新 dict，JSON 列才会被识别为已修改
                art.labels = {**(art.labels or {}), **updates[art.id]}
        for ev in events:
            if ev.labels_locked:
                continue
            counts = Counter(t for a in ev.articles if (t := (a.labels or {}).get("opportunity_type")))
            if counts and counts.most_common(1)[0][0] != ev.opportunity_type:
                ev.opportunity_type = counts.most_common(1)[0][0]
                stats["type_changed"] += 1
        session.commit()
        return plan | stats | {"errors": errors[:5], "usage": labeler.last_usage}
