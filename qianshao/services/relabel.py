"""重新打标：词典或提示词改了之后，用当前规则 / 大模型重标已入库的文章，并重建事件与自动关系。

人工成果不动：样例数据、人工锁定标签的事件、带人工核验结论的事件，连同它们下面的文章原样保留。
其余实时采集的事件会删除重建，挂在上面的自动关系和提醒随之重建（不推送 Webhook）。
"""

from datetime import timedelta

from sqlalchemy import or_, select

from .. import db
from ..db import utcnow
from ..models import Article, Event, FetchRun, Relation
from ..pipeline.cluster import assign
from ..pipeline.labeler import Labels, apply_preset, rule_label
from ..pipeline.runner import _CHANGE_RANK, _make_labeler, process_events
from ..rules import HUMAN_TIERS
from . import taxonomy_store

COST_PER_LLM_CALL = 0.001  # 美元；2026-11 用 deepseek-flash 实测 50 篇平均约 0.0008，取上限估算


def protected_event_ids(session) -> set[int]:
    ids = set(session.scalars(select(Event.id).where(or_(Event.data_status != "live", Event.labels_locked.is_(True)))))
    ids |= set(session.scalars(select(Relation.event_id).where(
        or_(Relation.reviewed_at.is_not(None), Relation.tier.in_(HUMAN_TIERS)))))
    return ids


def _rule(article: Article):
    source = article.source
    return rule_label(article.title, article.content or article.summary, article.published_at,
                      source.country_hint if source else "")


def relabel(dry_run: bool = False, use_llm: bool = True, force_llm: bool = False) -> dict:
    """默认复用已有的大模型标签（只重新聚类），只给规则打标的文章补调用；force_llm=True 时全部重打。
    use_llm=False：不调用大模型，规则打标的文章用当前规则重标，已有大模型标签照旧保留。"""
    with db.SessionLocal() as session:
        recent = utcnow() - timedelta(hours=1)
        if session.scalar(select(FetchRun.id).where(FetchRun.status == "running", FetchRun.started_at >= recent)):
            raise RuntimeError("有采集任务正在运行，重标会和它同时改写事件；请等采集结束后再执行")
        taxonomy_store.ensure_fresh(session)
        protected = protected_event_ids(session)
        articles = [a for a in session.scalars(select(Article).order_by(Article.published_at, Article.id)).all()
                    if a.event_id not in protected]
        # 已有的大模型标签默认复用；--no-llm 时同样保留，等于零成本重建事件与关系
        reuse = {a.id for a in articles if not force_llm and a.labeler == "llm" and a.labels}
        rule_labels = {a.id: _rule(a) for a in articles if a.id not in reuse}
        errors: list[dict] = []
        labeler = _make_labeler(errors) if use_llm and not dry_run else None
        llm_candidates = sum(1 for lab in rule_labels.values() if lab.countries) if use_llm else 0
        doomed = [i for i in session.scalars(select(Event.id).where(Event.data_status == "live")).all()
                  if i not in protected]
        plan = {"articles": len(articles), "llm_reused": len(reuse), "llm_calls_planned": llm_candidates,
                "events_rebuilt": len(doomed),
                "events_protected": len(protected), "estimated_cost_usd": round(llm_candidates * COST_PER_LLM_CALL, 3)}
        if dry_run:
            return plan
        if use_llm and labeler is None:
            raise RuntimeError("大模型打标未就绪：" + "；".join(e["error"] for e in errors) if errors
                               else "大模型打标未开启（QS_LLM_ENABLED=false）")

        for art in articles:
            art.event_id = None
        session.flush()
        for event_id in doomed:
            session.delete(session.get(Event, event_id))
        session.commit()

        changes: dict[int, str] = {}
        stats = {"relevant": 0, "llm_calls": 0, "llm_failed": 0}
        usage = {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0}
        for art in articles:
            if art.id in reuse:
                labels = Labels.from_json(art.labels)
            else:
                labels = rule_labels[art.id]
            if labeler and labels.countries and art.id not in reuse:
                stats["llm_calls"] += 1
                result = labeler.label(title=art.title, body=art.content or art.summary,
                                       source_name=art.source.name if art.source else art.domain,
                                       published_at=art.published_at, base=labels)
                stats["llm_failed"] += result is None
                labels = result or labels
                for key, value in (labeler.last_usage or {}).items():
                    usage[key] += value
            labels = apply_preset(labels, (art.labels or {}).get("preset"))  # 世界银行公告等结构化字段重标后照旧
            labels.title_zh = labels.title_zh or (art.labels or {}).get("title_zh") or ""
            labels.summary_zh = labels.summary_zh or (art.labels or {}).get("summary_zh") or ""
            art.labels, art.labeler, art.relevant = labels.to_json(), labels.labeler, labels.relevant
            session.flush()
            if labels.relevant:
                stats["relevant"] += 1
                event, change = assign(session, art, labels, art.source)
                if _CHANGE_RANK[change] >= _CHANGE_RANK.get(changes.get(event.id, "mention"), 0):
                    changes[event.id] = change
            session.commit()

        new_relations, alerts = process_events(session, changes)
        session.commit()
        return plan | stats | {"events": len(changes), "new_relations": new_relations, "alerts": len(alerts),
                               "usage": usage, "errors": errors}
