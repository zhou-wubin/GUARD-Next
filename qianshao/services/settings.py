"""后台可改的配置。代码 / .env 提供默认值，数据库只存改动过的项，改完即时生效，不用重启。"""

import time
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from .. import taxonomy as tx
from ..config import get_settings
from ..db import utcnow
from ..models import Setting


@dataclass(frozen=True)
class Spec:
    group: str
    label: str
    kind: type
    choices: tuple = ()
    secret: bool = False
    help: str = ""
    minimum: float | None = None
    maximum: float | None = None
    choice_labels: dict = field(default_factory=dict)


SPECS: dict[str, Spec] = {
    "llm_enabled": Spec("llm", "开启大模型打标", bool, help="关闭时只用规则词典打标"),
    "llm_provider": Spec("llm", "供应商", str, ("qwen", "deepseek", "claude"), help="支持阿里云百炼千问、DeepSeek 和 Claude"),
    "llm_model": Spec("llm", "模型", str, help="留空用供应商默认：qwen-flash / deepseek-flash / claude-opus-5-5"),
    "qwen_api_key": Spec("llm", "百炼 API Key", str, secret=True,
                         help="使用百炼模型 API 密钥；密钥地域须与接口地址一致"),
    "qwen_base_url": Spec("llm", "百炼接口地址", str,
                          help="默认北京；其他地域请填对应的百炼 OpenAI 兼容地址（以 /compatible-mode/v1 结尾）"),
    "deepseek_api_key": Spec("llm", "DeepSeek API Key", str, secret=True),
    "anthropic_api_key": Spec("llm", "Claude API Key", str, secret=True),
    "llm_daily_limit": Spec("llm", "每日调用上限", int, help="超过后当天其余文章只用规则打标；0 表示不限"),
    "webhook_url": Spec("push", "Webhook 地址", str, secret=True, help="企业微信 / 钉钉 / 飞书机器人地址"),
    "webhook_format": Spec("push", "消息格式", str, ("wecom", "dingtalk", "feishu", "json")),
    "push_kinds": Spec("push", "推送哪些级别", list, ("strong", "watch", "opportunity", "weak"),
                       help="默认只推强提醒；其余级别只进消息中心"),
    # ---------------------------------------------------------------- 知识库向量检索
    "embedding_provider": Spec("embedding", "向量检索方式", str, ("off", "local", "api"),
                               help="local 用本机模型，资料不出机器；api 用 OpenAI 兼容接口，会把问题与资料片段发给服务商"),
    "embedding_model": Spec("embedding", "向量模型", str,
                            help="local 默认 intfloat/multilingual-e5-small；api 填服务商的模型名，如 text-embedding-3-small"),
    "embedding_base_url": Spec("embedding", "接口地址", str, help="api 方式使用，例如 https://api.deepseek.com"),
    "embedding_api_key": Spec("embedding", "接口密钥", str, secret=True),
    # ---------------------------------------------------------------- 业务规则参数
    "freshness_days": Spec("rules", "新鲜度天数", int, minimum=1, maximum=365,
                           help="事件日期和最近新事态都超过这个天数，归为「历史背景」：不再产生提醒、不派行动（PRD 铁律 R5）"),
    "cluster_window_days": Spec("rules", "聚类时间窗口（天）", int, minimum=1, maximum=30,
                                help="只在事件日期前后这么多天内找同一事件；调大更容易把后续报道并进来，也更容易合错"),
    "cluster_threshold": Spec("rules", "归入同一事件的相似度门槛", float, minimum=0.1, maximum=0.9,
                              help="综合相似度（标题、地点 / 机构、标签）达到这个值才合并；调高拆得更细，调低合得更多"),
    "cross_border_title": Spec("rules", "跨国合并：标题相似度门槛", float, minimum=0.2, maximum=0.95,
                               help="两篇报道的国家没有交集时（泛非事件常见），标题相似度达到这个值才合并"),
    "cross_border_title_with_org": Spec("rules", "跨国合并：主体机构相同时的标题门槛", float, minimum=0.1, maximum=0.9,
                                        help="国家没有交集、但提到同一机构时，标题相似度达到这个值即可合并"),
    "cross_border_mechanisms": Spec("rules", "允许跨国匹配的影响机制", list, tuple(tx.MECHANISM_ZH),
                                    choice_labels=dict(tx.MECHANISM_ZH),
                                    help="勾选的机制允许别国事件连到项目（如经第三国枢纽中转的航空）；不勾的只看同国事件"),
    "review_interval_days": Spec("rules", "知识库复审间隔（天）", int, minimum=30, maximum=1095,
                                 help="资料没有复核记录时，按「发布日 + 这个天数」算下次复核；有过复核记录就用记录里的日期"),
    "china_safety_net": Spec("rules", "涉中资兜底", bool,
                             help="大模型认定涉中资、识别出非洲国家且不是「无关」类型时，一律判为相关，避免漏掉涉中资新闻"),
}


def _defaults() -> dict[str, Any]:
    s = get_settings()
    return {
        "llm_enabled": s.llm_enabled, "llm_provider": s.llm_provider, "llm_model": s.llm_model,
        "deepseek_api_key": s.deepseek_api_key, "anthropic_api_key": s.anthropic_api_key, "llm_daily_limit": 0,
        "qwen_api_key": s.qwen_api_key, "qwen_base_url": s.qwen_base_url,
        "webhook_url": s.webhook_url, "webhook_format": s.webhook_format, "push_kinds": ["strong"],
        "freshness_days": s.freshness_days, "cluster_window_days": 7, "cluster_threshold": 0.35,
        "cross_border_title": 0.45, "cross_border_title_with_org": 0.30, "cross_border_mechanisms": ["aviation"],
        "china_safety_net": True, "review_interval_days": 365,
        "embedding_provider": s.embedding_provider, "embedding_model": s.embedding_model,
        "embedding_base_url": s.embedding_base_url, "embedding_api_key": s.embedding_api_key,
    }


def get_all(session: Session) -> dict[str, Any]:
    values = _defaults()
    for row in session.scalars(select(Setting).where(Setting.key.in_(SPECS))).all():
        values[row.key] = (row.value or {}).get("v", values[row.key])
    return values


def get(session: Session, key: str) -> Any:
    return get_all(session)[key]


def _coerce(key: str, value: Any) -> Any:
    spec = SPECS[key]
    if spec.kind is bool:
        if not isinstance(value, bool):
            raise ValueError(f"{spec.label}应为开 / 关")
        return value
    if spec.kind in (int, float):
        try:
            number = spec.kind(value)
            if spec.kind is int and number != float(value):
                raise ValueError
        except (TypeError, ValueError):
            raise ValueError(f"{spec.label}应为{'整数' if spec.kind is int else '数字'}") from None
        low = 0 if spec.minimum is None else spec.minimum
        if spec.maximum is None and number < low:
            raise ValueError(f"{spec.label}不能小于 {low}")
        if spec.maximum is not None and not low <= number <= spec.maximum:
            raise ValueError(f"{spec.label}应在 {low} – {spec.maximum} 之间")
        return number
    if spec.kind is list:
        if not isinstance(value, list) or any(v not in spec.choices for v in value):
            raise ValueError(f"{spec.label}只能从 {', '.join(spec.choices)} 中选择")
        return list(dict.fromkeys(value))
    text = str(value or "").strip()
    if spec.choices and text not in spec.choices:
        raise ValueError(f"{spec.label}只能是 {', '.join(spec.choices)}")
    return text


def update(session: Session, changes: dict[str, Any], user: str = "") -> dict[str, Any]:
    """只接受 SPECS 里的键。密钥字段传 None 表示不改，传空字符串表示清空（回落到 .env）。"""
    for key, value in changes.items():
        if key not in SPECS:
            raise ValueError(f"未知配置项：{key}")
        if SPECS[key].secret and value is None:
            continue
        coerced = _coerce(key, value)
        row = session.get(Setting, key)
        if SPECS[key].secret and coerced == "":
            if row is not None:
                session.delete(row)
            continue
        if row is None:
            row = Setting(key=key, value={"v": coerced})
            session.add(row)
        row.value, row.updated_at, row.updated_by = {"v": coerced}, utcnow(), user
    session.flush()
    invalidate()
    return get_all(session)


def reset(session: Session, keys: list[str]) -> None:
    """恢复默认：删掉数据库里的值，回落到代码 / .env 默认值。"""
    for key in keys:
        if key not in SPECS:
            raise ValueError(f"未知配置项：{key}")
        row = session.get(Setting, key)
        if row is not None:
            session.delete(row)
    session.flush()
    invalidate()


# 流水线和序列化里频繁读取的参数走进程内缓存；本进程保存时立即失效，其他进程最多晚 CACHE_SECONDS 秒生效
CACHE_SECONDS = 10
_cache: dict = {"at": 0.0, "values": None}


def cached(key: str) -> Any:
    now = time.monotonic()
    if _cache["values"] is None or now - _cache["at"] > CACHE_SECONDS:
        with db.SessionLocal() as session:
            _cache["values"] = get_all(session)
        _cache["at"] = now
    return _cache["values"][key]


def invalidate() -> None:
    _cache["values"] = None


def mask(secret: str) -> str:
    return f"已配置 ·····{secret[-4:]}" if len(secret) >= 8 else ("已配置" if secret else "")


def public(session: Session, group: str) -> dict:
    """给后台界面看的配置：密钥只显示末四位，并说明当前值来自数据库还是 .env。"""
    values = get_all(session)
    stored = {row.key: row for row in session.scalars(select(Setting).where(Setting.key.in_(SPECS))).all()}
    items = []
    for key, spec in SPECS.items():
        if spec.group != group:
            continue
        value = values[key]
        row = stored.get(key)
        items.append({
            "key": key, "label": spec.label, "type": spec.kind.__name__, "choices": list(spec.choices),
            "choice_labels": spec.choice_labels, "secret": spec.secret, "help": spec.help,
            "min": spec.minimum, "max": spec.maximum, "default": None if spec.secret else _defaults()[key],
            "value": mask(value) if spec.secret else value,
            "configured": bool(value) if spec.secret else None,
            "source": "后台" if row else ".env / 默认",
            "updated_at": row.updated_at.isoformat() if row else None,
            "updated_by": row.updated_by if row else "",
        })
    return {"group": group, "items": items}
