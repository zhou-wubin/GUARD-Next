"""百炼千问打标：非思考 JSON 模式，复用 GUARD 标签校验和每日调用上限。"""

import json
import logging
from datetime import datetime
from urllib.parse import urlsplit

import httpx

from ..config import get_settings
from .labeler import Labels, build_user_message, coerce_llm_output, json_format_instructions, merge_llm, system_prompt

log = logging.getLogger(__name__)
DEFAULT_MODEL = "qwen-flash"


def validate_base_url(value: str) -> str:
    url = urlsplit(value.strip())
    host = url.hostname or ""
    if (url.scheme != "https" or url.username or url.password or url.query or url.fragment
            or url.port not in (None, 443)
            or not (host in ("dashscope.aliyuncs.com", "dashscope-intl.aliyuncs.com")
                    or host.endswith(".maas.aliyuncs.com"))
            or url.path.rstrip("/") != "/compatible-mode/v1"):
        raise ValueError("百炼接口须使用阿里云官方 HTTPS 地址，并以 /compatible-mode/v1 结尾")
    return value.strip().rstrip("/") + "/"


class QwenLabeler:
    def __init__(self, model: str | None = None, api_key: str | None = None,
                 base_url: str | None = None, transport: httpx.BaseTransport | None = None):
        s = get_settings()
        key = api_key or s.qwen_api_key
        if not key:
            raise ValueError("请先配置百炼 API Key（QS_QWEN_API_KEY / DASHSCOPE_API_KEY）")
        self.model = model or DEFAULT_MODEL
        self.http = httpx.Client(base_url=validate_base_url(base_url or s.qwen_base_url),
                                 headers={"Authorization": f"Bearer {key}"}, timeout=90, transport=transport)
        self.system = system_prompt() + json_format_instructions()
        self.last_usage: dict | None = None
        self.last_error = ""

    def label(self, *, title: str, body: str, source_name: str, published_at: datetime | None,
              base: Labels) -> Labels | None:
        payload = {
            "model": self.model,
            "messages": [{"role": "system", "content": self.system},
                         {"role": "user", "content": build_user_message(title=title, body=body,
                          source_name=source_name, published_at=published_at)}],
            "response_format": {"type": "json_object"},
            "enable_thinking": False,
            "max_tokens": 4096,
        }
        self.last_usage, self.last_error = None, ""
        for _ in range(2):
            try:
                response = self.http.post("chat/completions", json=payload)
                response.raise_for_status()
                data = response.json()
                usage = data.get("usage") or {}
                total = self.last_usage or {"input": 0, "output": 0, "cache_write": 0, "cache_read": 0}
                cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0)
                total["input"] += max(0, usage.get("prompt_tokens", 0) - cached)
                total["cache_read"] += cached
                total["output"] += usage.get("completion_tokens", 0)
                self.last_usage = total
                choice = (data.get("choices") or [{}])[0]
                if choice.get("finish_reason") != "stop":
                    self.last_error = "模型输出未完成，请重试或调整输出长度"
                    break
                content = (choice.get("message") or {}).get("content") or ""
                parsed = json.loads(content)
                if not isinstance(parsed, dict):
                    raise ValueError("expected JSON object")
                result = merge_llm(base, coerce_llm_output(parsed))
                self.last_error = ""
                return result
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                hint = {401: "请检查密钥及所属地域", 403: "请检查模型权限及服务开通状态",
                        429: "请求限流或额度不足"}.get(code, "请检查模型名称和百炼服务状态")
                self.last_error = f"百炼接口错误 {code}：{hint}"
                break
            except httpx.HTTPError:
                self.last_error = "无法连接百炼，请检查接口地址和服务器网络"
                break
            except (ValueError, KeyError, TypeError, AttributeError, IndexError):
                self.last_error = "百炼未返回可用的标签 JSON"
        log.warning("百炼千问打标失败，回退规则：%s", self.last_error)
        return None
