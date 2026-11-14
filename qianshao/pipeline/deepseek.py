"""DeepSeek 打标（OpenAI 兼容的 /chat/completions 接口），国内服务器可直接访问。

JSON 模式只保证输出是合法 JSON、不校验字段，所以提示词里附了格式示例，结果统一过 coerce_llm_output。
"""

import json
import logging
from datetime import datetime

import httpx

from ..config import get_settings
from .labeler import Labels, build_user_message, coerce_llm_output, json_format_instructions, merge_llm, system_prompt

log = logging.getLogger(__name__)
DEFAULT_MODEL = "deepseek-flash"


def _error_message(resp: httpx.Response) -> str:
    try:
        return resp.json()["error"]["message"]
    except (ValueError, KeyError, TypeError):
        return resp.text[:200]


class DeepSeekLabeler:
    def __init__(self, model: str | None = None, api_key: str | None = None,
                 transport: httpx.BaseTransport | None = None):
        s = get_settings()
        key = api_key or s.deepseek_api_key
        if not key:
            raise ValueError("未配置 DEEPSEEK_API_KEY")
        self.model = model or DEFAULT_MODEL
        self.http = httpx.Client(base_url=s.deepseek_base_url, headers={"Authorization": f"Bearer {key}"},
                                 timeout=120, transport=transport)
        self.system = system_prompt() + json_format_instructions()
        self.last_usage: dict | None = None
        self.last_error = ""

    def _add_usage(self, usage: dict) -> None:
        total = self.last_usage or {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0}
        total["input"] += usage.get("prompt_cache_miss_tokens", usage.get("prompt_tokens", 0))
        total["cache_read"] += usage.get("prompt_cache_hit_tokens", 0)
        total["output"] += usage.get("completion_tokens", 0)
        self.last_usage = total

    def label(self, *, title: str, body: str, source_name: str, published_at: datetime | None,
              base: Labels) -> Labels | None:
        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": self.system},
                {"role": "user", "content": build_user_message(title=title, body=body, source_name=source_name,
                                                               published_at=published_at)},
            ],
            "response_format": {"type": "json_object"},
            "reasoning_effort": "low",
            "max_tokens": 8192,  # 思考过程也计入上限，留足余量以免 JSON 被截断
        }
        self.last_usage, self.last_error = None, ""
        for _ in range(2):  # 官方说明 JSON 模式偶尔返回空内容，重试一次
            try:
                resp = self.http.post("/chat/completions", json=payload)
                resp.raise_for_status()
            except httpx.HTTPStatusError as exc:
                self.last_error = f"接口错误 {exc.response.status_code}：{_error_message(exc.response)}"
                break
            except httpx.HTTPError as exc:
                self.last_error = f"连接失败：{exc}"
                break
            data = resp.json()
            self._add_usage(data.get("usage") or {})
            choice = (data.get("choices") or [{}])[0]
            finish = choice.get("finish_reason")
            content = ((choice.get("message") or {}).get("content") or "").strip()
            if finish != "stop":
                self.last_error = f"未完成（{finish}）"
                break
            if not content:
                self.last_error = "返回内容为空"
                continue
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError:
                self.last_error = "返回的不是合法 JSON"
                continue
            self.last_error = ""
            return merge_llm(base, coerce_llm_output(parsed))
        log.warning("DeepSeek %s，本篇回退到规则打标：%s", self.last_error, title)
        return None
