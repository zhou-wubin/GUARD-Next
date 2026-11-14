import json
from datetime import date

import httpx
import pytest

from qianshao.pipeline.deepseek import DeepSeekLabeler
from qianshao.pipeline.labeler import coerce_llm_output, json_format_instructions, rule_label
from qianshao.pipeline.llm import make_llm_labeler

GOOD = {
    "relevant": True, "kind": "risk", "countries": ["ken"], "primary_country": "KEN", "industry": "mining",
    "segment": "extraction", "subtypes": ["quarry"], "risk_tags": ["eco_compliance", "made_up_tag"],
    "opportunity_type": "", "severity": "medium", "event_date": "2026-10-07", "locations": ["naivasha"],
    "organizations": ["NEMA"], "mechanisms": [], "china_related": True, "title_zh": "奈瓦沙采石抗议",
    "summary_zh": "居民抗议。", "attribution_note": "",
}


def _completion(content: str, finish: str = "stop") -> dict:
    return {
        "choices": [{"message": {"role": "assistant", "content": content}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 3000, "prompt_cache_hit_tokens": 2500, "prompt_cache_miss_tokens": 500,
                  "completion_tokens": 300},
    }


def _labeler(responses: list[httpx.Response], seen: list | None = None) -> DeepSeekLabeler:
    queue = list(responses)

    def handler(request: httpx.Request):
        if seen is not None:
            seen.append(json.loads(request.content))
        return queue.pop(0)

    return DeepSeekLabeler(api_key="sk-test", transport=httpx.MockTransport(handler))


def _label(labeler):
    base = rule_label("Residents protest at Naivasha quarry", "", None)
    return labeler.label(title="Residents protest at Naivasha quarry", body="...", source_name="Mock",
                         published_at=None, base=base)


def test_coerce_fills_missing_and_drops_unknown():
    out = coerce_llm_output({"kind": "rumour", "countries": ["ken", "XXX", 3], "severity": "extreme"})
    assert out["kind"] == "none" and out["severity"] == "watch" and out["industry"] == "other"
    assert out["countries"] == ["KEN"]
    assert out["risk_tags"] == [] and out["china_related"] is False and out["title_zh"] == ""


def test_china_related_events_are_always_relevant():
    from qianshao.pipeline.labeler import merge_llm

    base = rule_label("x", "", None)
    data = coerce_llm_output(GOOD | {"relevant": False, "china_related": True})
    assert merge_llm(base, data).relevant
    # 类型为 none（与风险、机会都无关）时不兜底
    assert not merge_llm(base, data | {"kind": "none"}).relevant


def test_labels_json_roundtrip():
    from qianshao.pipeline.labeler import Labels, merge_llm

    labels = merge_llm(rule_label("x", "", None), coerce_llm_output(GOOD))
    assert Labels.from_json(labels.to_json()) == labels


def test_prompt_mentions_json_with_example():
    text = json_format_instructions()
    assert "json" in text and '"primary_country": "KEN"' in text


def test_deepseek_labels_and_reports_usage():
    seen = []
    labeler = _labeler([httpx.Response(200, json=_completion(json.dumps(GOOD)))], seen)
    labels = _label(labeler)
    assert labels.labeler == "llm" and labels.relevant
    assert labels.countries == ["KEN"] and labels.risk_tags == ["eco_compliance"]
    assert labels.locations == ["Naivasha"] and labels.event_date == date(2026, 10, 7)
    assert labeler.last_usage == {"input": 500, "output": 300, "cache_write": 0, "cache_read": 2500}
    body = seen[0]
    assert body["model"] == "deepseek-flash" and body["response_format"] == {"type": "json_object"}


def test_deepseek_retries_empty_content():
    labeler = _labeler([httpx.Response(200, json=_completion("   ")),
                        httpx.Response(200, json=_completion(json.dumps(GOOD)))])
    assert _label(labeler) is not None
    assert labeler.last_usage["output"] == 600  # 两次调用的用量都计入


def test_deepseek_api_error_falls_back():
    labeler = _labeler([httpx.Response(401, json={"error": {"message": "Authentication Fails"}})])
    assert _label(labeler) is None
    assert "401" in labeler.last_error and "Authentication" in labeler.last_error


def test_deepseek_truncated_output_falls_back():
    labeler = _labeler([httpx.Response(200, json=_completion('{"relevant": tr', finish="length"))])
    assert _label(labeler) is None and "length" in labeler.last_error


def test_factory_requires_key(monkeypatch):
    from qianshao import config

    monkeypatch.setattr(config.get_settings(), "deepseek_api_key", "")
    with pytest.raises(ValueError, match="DEEPSEEK_API_KEY"):
        make_llm_labeler("deepseek")
    with pytest.raises(ValueError, match="未知"):
        make_llm_labeler("gpt")
