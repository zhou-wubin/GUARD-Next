"""标签词典的后台编辑：存数据库，按需重编译匹配器。

web 和 worker 是两个进程。保存时 web 立即重编译；worker 在每次采集、重标开始前比对「改动签名」，有变化就重新加载。
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import taxonomy as tx
from ..db import utcnow
from ..models import TermOverride

GROUPS: dict[str, dict] = {
    "risk_tag": {"label": "风险标签", "help": "命中后给文章打上对应风险标签（标题命中权重 3，正文 1，合计 ≥2 生效）"},
    "industry": {"label": "行业", "help": "判断文章属于哪个行业"},
    "segment": {"label": "行业细分环节", "help": "行业确定后再判断环节"},
    "subtype": {"label": "矿种 / 作物", "help": "行业确定后再判断矿种或作物"},
    "opportunity": {"label": "机会类型", "help": "招标、优惠政策、融资窗口等机会信号"},
    "mechanism": {"label": "影响机制", "help": "与项目依赖的机制对应（航空、港口、电力、道路……）"},
    "severity": {"label": "严重度判定词", "help": "高风险词出现在标题或正文出现 2 次 → 高风险；中风险词 → 中风险"},
    "china": {"label": "涉中资判定词", "help": "命中任一词即标记为涉中资"},
    "place": {"label": "地名 → 国家", "help": "地名同时用于判断国家和事件聚类；可以新增", "can_add": True},
    "org": {"label": "机构 / 企业别名", "help": "同一机构的多种写法统一成一个名字，便于跨语言聚类；可以新增", "can_add": True},
    "country": {"label": "国家名称写法", "help": "各语言的国名、国民称谓"},
    "foreign": {"label": "非洲以外地名", "help": "文中这些地名明显占多数时，不套用信源的默认国家"},
}

_applied = {"signature": None}


def _rows(session: Session) -> list[TermOverride]:
    return session.scalars(select(TermOverride).order_by(TermOverride.id)).all()


def signature(session: Session) -> tuple:
    count, latest = session.execute(select(func.count(TermOverride.id), func.max(TermOverride.updated_at))).one()
    return count, latest


def ensure_fresh(session: Session) -> None:
    sig = signature(session)
    if sig != _applied["signature"]:
        tx.apply_overrides([_as_dict(r) for r in _rows(session)])
        _applied["signature"] = sig


def reset_cache() -> None:
    """测试切换数据库时用：下次 ensure_fresh 一定重新加载。"""
    _applied["signature"] = None
    tx.apply_overrides([])


def _as_dict(r: TermOverride) -> dict:
    return {"group": r.group, "key": r.key, "added": r.added or [], "removed": r.removed or [], "meta": r.meta or {},
            "is_new": r.is_new}


# ---------------------------------------------------------------- 给后台界面的列表
def _default_entries() -> dict[str, list[tuple[str, str, list[str]]]]:
    """每组的默认条目：[(键, 中文名, 默认词条)]。"""
    d = tx.DEFAULTS
    out: dict[str, list] = {g: [] for g in GROUPS}
    out["risk_tag"] = [(k, zh, terms) for k, (zh, terms) in d["RISK_TAGS"].items()]
    out["opportunity"] = [(k, zh, terms) for k, (zh, terms) in d["OPPORTUNITY_TYPES"].items()]
    out["mechanism"] = [(k, zh, terms) for k, (zh, terms) in d["MECHANISMS"].items()]
    for ind, v in d["INDUSTRIES"].items():
        out["industry"].append((ind, v["zh"], v["terms"]))
        out["segment"] += [(f"{ind}.{s}", f"{v['zh']} · {zh}", t) for s, (zh, t) in v["segments"].items()]
        out["subtype"] += [(f"{ind}.{s}", f"{v['zh']} · {zh}", t) for s, (zh, t) in v["subtypes"].items()]
    out["severity"] = [("high", "高风险", d["SEVERITY_HIGH"]), ("medium", "中风险", d["SEVERITY_MEDIUM"])]
    out["china"] = [("china", "涉中资", d["CHINA_TERMS"])]
    out["foreign"] = [("foreign", "非洲以外地名", d["FOREIGN_TERMS"])]
    out["place"] = [(k, f"{d['PLACE_ZH'][k]} · {tx.COUNTRY_ZH.get(d['PLACE_COUNTRY'][k], '')}", t)
                    for k, t in d["PLACE_TERMS"].items()]
    out["org"] = [(k, k, t) for k, t in d["ORGANIZATIONS"].items()]
    out["country"] = [(k, tx.COUNTRY_ZH[k], t) for k, t in d["COUNTRY_TERMS"].items()]
    return out


def listing(session: Session) -> dict:
    overrides = {(r.group, r.key): r for r in _rows(session)}
    groups = []
    for group, entries in _default_entries().items():
        items = []
        for key, label, default in entries:
            r = overrides.pop((group, key), None)
            items.append(_item(key, label, default, r))
        for (g, key), r in list(overrides.items()):  # 后台新增的地名 / 机构
            if g != group:
                continue
            meta = r.meta or {}
            label = f"{meta.get('zh') or key} · {tx.COUNTRY_ZH.get(meta.get('country'), '')}" if group == "place" else key
            base = [key, *([meta["zh"]] if meta.get("zh") else [])] if group == "place" else []
            items.append(_item(key, label, base, r, is_new=True))
            overrides.pop((g, key))
        groups.append({"group": group, **GROUPS[group], "items": items,
                       "modified": sum(1 for i in items if i["modified"])})
    return {"groups": groups, "version": tx.VERSION}


def _item(key: str, label: str, default: list[str], r: TermOverride | None, is_new: bool = False) -> dict:
    added, removed = (r.added or [], r.removed or []) if r else ([], [])
    return {"key": key, "label": label, "default": default, "added": added, "removed": removed,
            "effective": tx.merge_terms(default, added, removed), "is_new": is_new, "modified": r is not None,
            "meta": (r.meta or {}) if r else {}, "updated_at": r.updated_at.isoformat() if r else None,
            "updated_by": r.updated_by if r else ""}


# ---------------------------------------------------------------- 增删改
def _known_keys(group: str) -> set[str]:
    return {key for key, _, _ in _default_entries()[group]}


def save(session: Session, group: str, key: str, added: list[str], removed: list[str], user: str = "",
         meta: dict | None = None, create: bool = False) -> None:
    if group not in GROUPS:
        raise ValueError(f"未知的词典分组：{group}")
    key = (key or "").strip()
    if not key:
        raise ValueError("条目名称不能为空")
    added = list(dict.fromkeys(tx.validate_term(t) for t in added if t and t.strip()))
    removed = list(dict.fromkeys(t.strip() for t in removed if t and t.strip()))
    row = session.scalar(select(TermOverride).where(TermOverride.group == group, TermOverride.key == key))
    known = key in _known_keys(group)
    if create:
        if not GROUPS[group].get("can_add"):
            raise ValueError(f"「{GROUPS[group]['label']}」不能新增条目，只能增删关键词")
        if known or (row is not None and row.is_new):
            raise ValueError(f"已有条目：{key}")
        if group == "place" and (meta or {}).get("country") not in tx.COUNTRY_ZH:
            raise ValueError("新增地名必须选择所属国家")
        if group == "org" and not added:
            raise ValueError("新增机构至少填一种写法")
    elif not known and (row is None or not row.is_new):
        raise ValueError(f"没有这个条目：{key}")
    is_new = create or (row is not None and row.is_new)
    if not is_new and not added and not removed:  # 改回和默认一样：删掉覆盖记录
        if row is not None:
            session.delete(row)
        session.flush()
        return
    if row is None:
        row = TermOverride(group=group, key=key, is_new=is_new)
        session.add(row)
    row.added, row.removed, row.updated_at, row.updated_by = added, removed, utcnow(), user
    if meta is not None:
        row.meta = {k: (v or "").strip() for k, v in meta.items() if k in ("country", "zh")}
    session.flush()


def delete(session: Session, group: str, key: str) -> None:
    """恢复默认；后台新增的条目则整条删除。"""
    row = session.scalar(select(TermOverride).where(TermOverride.group == group, TermOverride.key == key))
    if row is not None:
        session.delete(row)
        session.flush()
