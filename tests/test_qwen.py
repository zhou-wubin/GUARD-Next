import json

import httpx
import pytest

from qianshao import config
from qianshao.pipeline.labeler import rule_label
from qianshao.pipeline.llm import make_llm_labeler
from qianshao.pipeline.qwen import QwenLabeler, validate_base_url
from qianshao.services import settings


GOOD = {"relevant": True, "kind": "risk", "countries": ["KEN"], "primary_country": "KEN",
        "industry": "mining", "severity": "medium", "title_zh": "肯尼亚采石场污染抗议",
        "summary_zh": "监管机构要求采石场停工。", "risk_tags": ["eco_compliance"]}


def completion(content=None, finish="stop"):
    return {"choices": [{"message": {"content": json.dumps(GOOD) if content is None else content},
                         "finish_reason": finish}],
            "usage": {"prompt_tokens": 300, "completion_tokens": 80,
                      "prompt_tokens_details": {"cached_tokens": 100}}}


def client(responses, seen=None):
    queue = list(responses)

    def handler(request):
        if seen is not None:
            seen.append(request)
        return queue.pop(0)

    return QwenLabeler(api_key="private-test-key", transport=httpx.MockTransport(handler))


def label(labeler):
    return labeler.label(title="Residents protest at quarry in Kenya", body="NEMA ordered a stop.",
                         source_name="Test", published_at=None, base=rule_label("Kenya quarry", "", None))


def test_qwen_json_protocol_and_usage():
    seen = []
    labeler = client([httpx.Response(200, json=completion())], seen)
    result = label(labeler)
    assert result.labeler == "llm" and result.primary_country == "KEN"
    assert result.title_zh == GOOD["title_zh"]
    assert str(seen[0].url) == "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    body = json.loads(seen[0].content)
    assert body["model"] == "qwen-flash"
    assert body["enable_thinking"] is False
    assert body["response_format"] == {"type": "json_object"}
    assert "reasoning_effort" not in body
    assert labeler.last_usage == {"input": 200, "cache_read": 100, "output": 80, "cache_write": 0}


def test_qwen_retries_invalid_json_and_counts_both_responses():
    labeler = client([httpx.Response(200, json=completion("")), httpx.Response(200, json=completion())])
    assert label(labeler) is not None
    assert labeler.last_usage["output"] == 160
    assert labeler.last_error == ""


@pytest.mark.parametrize("response", [httpx.Response(200, json=completion(finish="length")),
                                      httpx.Response(401, json={"error": {"message": "private-test-key"}}),
                                      httpx.Response(200, json=[])])
def test_qwen_errors_fall_back_without_exposing_key(response):
    labeler = client([response, response])
    assert label(labeler) is None
    assert labeler.last_error and "private-test-key" not in labeler.last_error


@pytest.mark.parametrize("url", ["http://dashscope.aliyuncs.com/compatible-mode/v1",
                                 "https://attacker.invalid/compatible-mode/v1",
                                 "https://dashscope.aliyuncs.com.evil.invalid/compatible-mode/v1",
                                 "https://dashscope.aliyuncs.com/compatible-mode/v1?key=test"])
def test_qwen_does_not_send_key_to_untrusted_endpoint(url):
    with pytest.raises(ValueError, match="百炼接口"):
        validate_base_url(url)


def test_qwen_supports_workspace_endpoint():
    url = "https://workspace.cn-beijing.maas.aliyuncs.com/compatible-mode/v1"
    assert validate_base_url(url) == url + "/"


def test_qwen_factory_settings_masking_and_budget(session):
    settings.update(session, {"llm_provider": "qwen", "llm_model": "qwen-flash", "qwen_api_key": "test-secret-key",
                              "llm_daily_limit": 1})
    session.commit()
    labeler = make_llm_labeler(session=session)
    labeler.inner.http.close()
    seen = []
    inner = client([httpx.Response(200, json=completion())], seen)
    labeler.inner = inner
    assert label(labeler) is not None
    assert labeler.exhausted
    assert label(labeler) is None
    assert len(seen) == 1
    public = json.dumps(settings.public(session, "llm"), ensure_ascii=False)
    assert "test-secret-key" not in public
    assert make_llm_labeler(session=session).exhausted


def test_qwen_missing_key_is_clear(monkeypatch):
    monkeypatch.setattr(config.get_settings(), "qwen_api_key", "")
    with pytest.raises(ValueError, match="百炼 API Key"):
        QwenLabeler()
