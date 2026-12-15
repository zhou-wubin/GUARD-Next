"""按后台配置选择大模型打标供应商；记录每天的调用量和 token，执行每日调用上限。"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import db
from ..db import utcnow
from ..models import LlmUsage
from ..services import settings as config_store

DEFAULT_MODELS = {"qwen": "qwen-flash", "deepseek": "deepseek-flash", "claude": "claude-opus-5-5"}

# 美元 / 百万 token（2026-11 官网价）。DeepSeek 分峰谷，这里按高峰价保守估算；表里没有的模型只报 token 数
PRICES = {
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_write": 5.0, "cache_read": 0.20},
    "deepseek-flash": {"input": 0.30, "output": 1.20, "cache_write": 0.0, "cache_read": 0.006},
    "deepseek-v4-pro": {"input": 1.32, "output": 3.96, "cache_write": 0.0, "cache_read": 0.044},
}


def estimate_cost(model: str, usage: dict) -> float | None:
    price = PRICES.get(model)
    if price is None:
        return None
    return sum(usage.get(k, 0) * price[k] for k in price) / 1_000_000


def calls_today(session: Session) -> int:
    return session.scalar(select(func.coalesce(func.sum(LlmUsage.calls), 0)).where(LlmUsage.day == utcnow().date()))


def _record(provider: str, model: str, usage: dict | None, failed: bool) -> None:
    usage = usage or {}
    with db.SessionLocal() as session:
        day = utcnow().date()
        row = session.scalar(select(LlmUsage).where(LlmUsage.day == day, LlmUsage.model == model))
        if row is None:
            row = LlmUsage(day=day, provider=provider, model=model, calls=0, failures=0, input_tokens=0,
                           output_tokens=0, cache_write_tokens=0, cache_read_tokens=0)
            session.add(row)
        row.calls += 1
        row.failures += int(failed)
        row.input_tokens += usage.get("input", 0)
        row.output_tokens += usage.get("output", 0)
        row.cache_write_tokens += usage.get("cache_write", 0)
        row.cache_read_tokens += usage.get("cache_read", 0)
        session.commit()


class BudgetedLabeler:
    """包一层：超过每日上限就不再调用（返回 None，调用方回退规则打标），每次调用都记账。"""

    def __init__(self, inner, provider: str, daily_limit: int, used_today: int):
        self.inner, self.provider, self.model = inner, provider, inner.model
        self.limit, self.used = daily_limit, used_today
        self.last_usage: dict | None = None
        self.last_error = ""

    @property
    def exhausted(self) -> bool:
        return self.limit > 0 and self.used >= self.limit

    def label(self, **kwargs):
        if self.exhausted:
            self.last_usage, self.last_error = None, f"今日大模型调用已达上限 {self.limit} 次"
            return None
        result = self.inner.label(**kwargs)
        self.used += 1
        self.last_usage, self.last_error = self.inner.last_usage, self.inner.last_error
        _record(self.provider, self.model, self.last_usage, result is None)
        return result


def make_llm_labeler(provider: str | None = None, session: Session | None = None) -> BudgetedLabeler:
    own = session is None
    session = session or db.SessionLocal()
    try:
        cfg = config_store.get_all(session)
        used = calls_today(session)
    finally:
        if own:
            session.close()
    chosen = provider or cfg["llm_provider"]
    # 后台填的模型名属于当前供应商；临时指定别的供应商时用那边的默认模型
    model = (cfg["llm_model"] if chosen == cfg["llm_provider"] else "") or DEFAULT_MODELS.get(chosen, "")
    if chosen == "qwen":
        from .qwen import QwenLabeler

        inner = QwenLabeler(model=model, api_key=cfg["qwen_api_key"] or None, base_url=cfg["qwen_base_url"])
    elif chosen == "deepseek":
        from .deepseek import DeepSeekLabeler

        inner = DeepSeekLabeler(model=model, api_key=cfg["deepseek_api_key"] or None)
    elif chosen == "claude":
        from .labeler import ClaudeLabeler

        inner = ClaudeLabeler(model=model, api_key=cfg["anthropic_api_key"] or None)
    else:
        raise ValueError(f"未知的打标模型供应商：{chosen}（可选 qwen / claude / deepseek）")
    return BudgetedLabeler(inner, chosen, cfg["llm_daily_limit"], used)


def llm_enabled(session: Session) -> bool:
    return bool(config_store.get(session, "llm_enabled"))
