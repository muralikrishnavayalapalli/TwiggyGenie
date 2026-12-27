import httpx
import pytest

from app.agent.llm import recover_tool_call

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
