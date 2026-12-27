import asyncio

import httpx
import pytest

from app.agent import llm
from app.agent.llm import recover_tool_call
from app.config import settings

BROKEN = '{"name": "preview_order", "arguments": {""}"}'


def rejected(generation, code="tool_use_failed"):
    body = {"error": {"code": code, "failed_generation": generation}}
    return httpx.Response(400, json=body)


def test_broken_arguments_for_preview_are_recovered():
    call = recover_tool_call(rejected(BROKEN))["tool_calls"][0]
    assert call["function"] == {"name": "preview_order", "arguments": "{}"}


@pytest.mark.parametrize(
    "response",
    [
        rejected('{"name": "add_to_cart", "arguments": {""}"}'),
        rejected(BROKEN, code="invalid_request"),
        httpx.Response(400, text="not json"),
    ],
)
def test_other_errors_are_not_recovered(response):
    assert recover_tool_call(response) is None


def test_fallback_model_is_used_when_the_first_is_out_of_quota(monkeypatch):
    seen = []
    real = httpx.AsyncClient

    def handler(request):
        seen.append(request.url.host)
        if request.url.host == "first.test":
            return httpx.Response(429, headers={"retry-after": "900"}, json={})
        return httpx.Response(200, json={"choices": [{"message": {"content": "hi"}}]})

    monkeypatch.setattr(
        llm.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(handler))
    )
    monkeypatch.setattr(settings, "llm_api_key", "key")
    monkeypatch.setattr(settings, "llm_base_url", "https://first.test/v1")
    monkeypatch.setattr(settings, "llm_fallback_base_url", "https://second.test/v1")
    monkeypatch.setattr(settings, "llm_fallback_model", "backup")
    assert asyncio.run(llm.complete([], []))["content"] == "hi"
    assert seen == ["first.test", "second.test"]
