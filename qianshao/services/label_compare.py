"""规则打标 vs Claude 打标：抽样已入库的文章逐篇对照。只读，不改数据库。"""

import json
import random
from datetime import datetime

from sqlalchemy import select

from .. import db
from .. import taxonomy as tx
from ..config import ROOT, get_settings
from ..models import Article
from ..pipeline.labeler import Labels, rule_label
from ..pipeline.llm import estimate_cost, make_llm_labeler
from . import taxonomy_store



def sample_articles(session, limit: int, seed: int = 7) -> list[Article]:
    """六成取规则判为相关的（看能去掉多少噪音），四成取识别出非洲国家但判为不相关的（看有没有漏）。"""
    arts = [a for a in session.scalars(select(Article).order_by(Article.id)).all() if (a.labels or {}).get("countries")]
    relevant = [a for a in arts if a.relevant]
    others = [a for a in arts if not a.relevant]
    rng = random.Random(seed)
    n_rel = min(len(relevant), round(limit * 0.6))
    n_oth = min(len(others), limit - n_rel)
    n_rel = min(len(relevant), limit - n_oth)
    return rng.sample(relevant, n_rel) + rng.sample(others, n_oth)


def _brief(labels: Labels | None) -> dict | None:
    if labels is None:
        return None
    return {
        "relevant": labels.relevant,
        "kind": labels.kind,
        "country": tx.COUNTRY_ZH.get(labels.primary_country, labels.primary_country or "—"),
        "industry": tx.INDUSTRY_ZH.get(labels.industry, labels.industry),
        "tags": [tx.RISK_TAG_ZH.get(t, t) for t in labels.risk_tags],
        "severity": tx.SEVERITY_ZH.get(labels.severity, labels.severity),
        "event_date": labels.event_date.isoformat() if labels.event_date else "",
        "china": labels.china_related,
        "title_zh": labels.title_zh,
        "summary_zh": labels.summary_zh,
        "attribution": labels.attribution_note,
    }


def compare(limit: int = 20, dry_run: bool = False, provider: str | None = None) -> dict:
    labeler = None if dry_run else make_llm_labeler(provider)
    rows, usage = [], {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0}
    with db.SessionLocal() as session:
        taxonomy_store.ensure_fresh(session)
        for art in sample_articles(session, limit):
            source = art.source
            body = art.content or art.summary
            base = rule_label(art.title, body, art.published_at, source.country_hint if source else "")
            row = {"id": art.id, "title": art.title, "url": art.url, "source": source.name if source else art.domain,
                   "has_full_text": bool(art.content), "rule": _brief(base), "llm": None, "error": ""}
            if labeler:
                result = labeler.label(title=art.title, body=body, source_name=row["source"],
                                       published_at=art.published_at, base=base)
                row["llm"], row["error"] = _brief(result), labeler.last_error
                for k, v in (labeler.last_usage or {}).items():
                    usage[k] += v
                print(f"  [{len(rows) + 1:>2}/{limit}] {'✓' if result else '✗ ' + labeler.last_error} {art.title[:70]}")
            rows.append(row)

    done = [r for r in rows if r["llm"]]
    stats = {
        "sampled": len(rows),
        "labeled": len(done),
        "rule_relevant": sum(r["rule"]["relevant"] for r in rows),
        "llm_relevant": sum(r["llm"]["relevant"] for r in done),
        "noise_removed": sum(r["rule"]["relevant"] and not r["llm"]["relevant"] for r in done),
        "recall_added": sum(not r["rule"]["relevant"] and r["llm"]["relevant"] for r in done),
        "country_changed": sum(r["rule"]["country"] != r["llm"]["country"] for r in done),
    }
    model = labeler.model if labeler else (get_settings().llm_model or get_settings().llm_provider)
    cost = estimate_cost(model, usage) if done else None
    report = {"generated_at": datetime.now().isoformat(timespec="minutes"), "model": model, "dry_run": dry_run,
              "stats": stats, "usage": usage, "cost_usd": cost, "rows": rows}
    out_dir = ROOT / "data" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"label_compare_{datetime.now():%Y%m%d_%H%M}.json"
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    report["path"] = str(path)
    return report
