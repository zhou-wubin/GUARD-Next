"""操作日志：谁、什么时候、改了什么。配置和词典的改动记录改前改后的值，可以回滚。

只允许回滚某个对象「最近的一次」改动：之后又改过的，要先回滚更新的那条，避免把别人后来的修改一起冲掉。
"""

from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import AuditLog, Setting, TermOverride, User
from . import settings as config_store
from . import taxonomy_store

ACTIONS = {
    "catalog.review": "目录字段核验",
    "settings.update": "修改配置", "settings.reset": "配置恢复默认",
    "taxonomy.save": "修改词典", "taxonomy.create": "新增词典条目", "taxonomy.delete": "词典恢复默认",
    "source.create": "新增信源", "source.update": "修改信源", "source.delete": "删除信源",
    "pipeline.run": "手动采集", "relabel.run": "重新打标",
    "user.create": "新建账号", "user.update": "修改账号", "user.password": "重置密码",
    "registration.approved": "通过注册申请", "registration.rejected": "驳回注册申请",
    "event.update": "修正事件标签", "event.merge": "合并事件", "event.split": "拆分事件",
    "suggestion.create": "提交纠错建议", "suggestion.accept": "采纳纠错建议", "suggestion.reject": "驳回纠错建议",
    "relation.verify": "核验为已核实直接影响", "relation.downgrade": "关系降为间接关联", "relation.reject": "驳回关系",
    "project.create": "新增项目", "project.update": "修改项目", "project.delete": "删除项目",
    "integration.key.created": "创建项目查询凭证", "integration.key.revoked": "撤销项目查询凭证",
    "knowledge.create": "添加专业资料", "knowledge.update": "更新专业资料",
}
REVERTIBLE = {"settings.update", "settings.reset", "taxonomy.save", "taxonomy.create", "taxonomy.delete"}
GROUP_ZH = {"llm": "大模型配置", "push": "推送渠道", "rules": "业务规则参数"}


def record(session: Session, user: User | None, action: str, target_type: str = "", target_id: Any = "",
           summary: str = "", before: dict | None = None, after: dict | None = None) -> AuditLog:
    log = AuditLog(user_id=user.id if user else None, username=user.username if user else "系统", action=action,
                   target_type=target_type, target_id=str(target_id), summary=summary[:2000], before=before,
                   after=after, revertible=action in REVERTIBLE)
    session.add(log)
    session.flush()
    return log


# ---------------------------------------------------------------- 配置
def settings_snapshot(session: Session, keys: list[str]) -> dict:
    """密钥只记「改过」，不记值：日志不该成为密钥的第二个存放处。"""
    values = config_store.get_all(session)
    stored = {r.key for r in session.scalars(select(Setting).where(Setting.key.in_(keys))).all()}
    return {"values": {k: values[k] for k in keys if not config_store.SPECS[k].secret},
            "stored": sorted(stored & set(keys)),
            "secrets": [k for k in keys if config_store.SPECS[k].secret]}


def _fmt(value: Any, key: str) -> str:
    spec = config_store.SPECS[key]
    if isinstance(value, bool):
        return "开启" if value else "关闭"
    if isinstance(value, list):
        return "、".join(spec.choice_labels.get(v, v) for v in value) or "（不选）"
    return str(value) if value not in ("", None) else "（空）"


def settings_summary(group: str, before: dict, after: dict) -> str:
    parts = []
    for key, new in after["values"].items():
        old = before["values"].get(key)
        if old != new:
            parts.append(f"{config_store.SPECS[key].label} {_fmt(old, key)} → {_fmt(new, key)}")
    parts += [f"{config_store.SPECS[k].label} 已修改" for k in after.get("secrets", [])]
    return f"{GROUP_ZH.get(group, group)}：" + ("；".join(parts) or "无变化")


def _revert_settings(session: Session, log: AuditLog, user: User) -> str:
    before, after = log.before or {}, log.after or {}
    keys = list(after.get("values", {}))
    current = settings_snapshot(session, keys)
    restore = {k: before["values"][k] for k in keys if k in before.get("stored", [])}
    reset = [k for k in keys if k not in before.get("stored", [])]
    if restore:
        config_store.update(session, restore, user=user.username)
    if reset:
        config_store.reset(session, reset)
    restored = settings_snapshot(session, keys)
    record(session, user, "settings.update", "settings", log.target_id,
           "回滚 #%d · %s" % (log.id, settings_summary(log.target_id, current, restored)), current, restored)
    note = "（密钥的修改不支持回滚，未变动）" if after.get("secrets") else ""
    return f"已回滚到修改前的值{note}"


# ---------------------------------------------------------------- 词典
def term_row(session: Session, group: str, key: str) -> dict | None:
    row = session.scalar(select(TermOverride).where(TermOverride.group == group, TermOverride.key == key))
    if row is None:
        return None
    return {"added": row.added or [], "removed": row.removed or [], "meta": row.meta or {}, "is_new": row.is_new}


def _set_term_row(session: Session, group: str, key: str, state: dict | None, user: User) -> None:
    row = session.scalar(select(TermOverride).where(TermOverride.group == group, TermOverride.key == key))
    if state is None:
        if row is not None:
            session.delete(row)
    else:
        if row is None:
            row = TermOverride(group=group, key=key)
            session.add(row)
        row.added, row.removed, row.meta, row.is_new = state["added"], state["removed"], state["meta"], state["is_new"]
        row.updated_at, row.updated_by = utcnow(), user.username
    session.flush()


def _revert_taxonomy(session: Session, log: AuditLog, user: User) -> str:
    group, key = log.target_id.split("|", 1)
    current = term_row(session, group, key)
    _set_term_row(session, group, key, (log.before or {}).get("row"), user)
    record(session, user, "taxonomy.save", "taxonomy", log.target_id, f"回滚 #{log.id} · {group} / {key}",
           {"row": current}, {"row": (log.before or {}).get("row")})
    return "词典条目已回滚"


# ---------------------------------------------------------------- 回滚与查询
def revert(session: Session, log: AuditLog, user: User) -> str:
    if not log.revertible:
        raise ValueError("这类操作不支持回滚")
    if log.reverted_at is not None:
        raise ValueError("这条已经回滚过了")
    later = session.scalar(select(AuditLog.id).where(
        AuditLog.target_type == log.target_type, AuditLog.target_id == log.target_id, AuditLog.id > log.id))
    if later is not None:
        raise ValueError(f"之后又有改动（#{later}），请先回滚更新的那条")
    message = _revert_settings(session, log, user) if log.target_type == "settings" else _revert_taxonomy(session, log, user)
    log.reverted_at, log.reverted_by = utcnow(), user.username
    session.flush()
    if log.target_type == "taxonomy":
        session.commit()
        taxonomy_store.ensure_fresh(session)
    return message


def log_out(log: AuditLog) -> dict:
    return {"id": log.id, "at": log.at.isoformat(), "username": log.username, "action": log.action,
            "action_zh": ACTIONS.get(log.action, log.action), "target_type": log.target_type,
            "target_id": log.target_id, "summary": log.summary, "before": log.before, "after": log.after,
            "revertible": log.revertible and log.reverted_at is None,
            "reverted_at": log.reverted_at.isoformat() if log.reverted_at else None, "reverted_by": log.reverted_by}
