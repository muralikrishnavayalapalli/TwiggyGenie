import asyncio
import logging
import re
from uuid import uuid4

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


# These tools take no arguments, so whatever the model wrote for them can be ignored.
NO_ARGUMENT_TOOLS = {"preview_order", "view_cart"}


class LLMError(Exception):
    pass


def recover_tool_call(response: httpx.Response) -> dict | None:
    """Groq rejects a reply when gpt-oss writes bad JSON for a tool with no arguments."""
    try:
        error = response.json()["error"]
        if error.get("code") != "tool_use_failed":
            return None
        match = re.search(r'"name"\s*:\s*"(\w+)"', error["failed_generation"])
    except (ValueError, KeyError, TypeError):
        return None
    if not match or match.group(1) not in NO_ARGUMENT_TOOLS:
        return None
    call = {"name": match.group(1), "arguments": "{}"}
    return {
        "content": "",
        "tool_calls": [{"id": f"call_{uuid4().hex}", "type": "function", "function": call}],
    }


def targets() -> list[tuple[str, str, str]]:
    """(base url, key, model) for the main model and the optional fallback."""
    main = (settings.llm_base_url, settings.llm_api_key, settings.llm_model)
    if not settings.llm_fallback_model:
        return [main]
    fallback = (
        settings.llm_fallback_base_url or settings.llm_base_url,
        settings.llm_fallback_api_key or settings.llm_api_key,
        settings.llm_fallback_model,
    )
    return [main, fallback]


async def post(client, target: tuple[str, str, str], messages: list, tools: list):
    base_url, key, model = target
    payload = {"model": model, "messages": messages, "tools": tools, "temperature": 0}
    headers = {"Authorization": f"Bearer {key.strip()}"}
    url = f"{base_url.strip().rstrip('/')}/chat/completions"
    return await client.post(url, json=payload, headers=headers)


async def complete(messages: list[dict], tools: list[dict]) -> dict:
    if not settings.llm_api_key:
        raise LLMError("The assistant is not configured yet.")
    status = None
    async with httpx.AsyncClient(timeout=45) as client:
        for target in targets():
            # One retry only: every attempt counts against the daily request quota.
            for attempt in range(2):
                try:
                    response = await post(client, target, messages, tools)
                except httpx.HTTPError:
                    logger.warning("LLM %s did not respond", target[2])
                    break
                status = response.status_code
                if status == 200:
                    data = response.json()
                    return {**data["choices"][0]["message"], "usage": data.get("usage")}
                logger.warning("LLM %s returned %s: %s", target[2], status, response.text[:500])
                recovered = recover_tool_call(response)
                if recovered:
                    return recovered
                wait = float(response.headers.get("retry-after", 2))
                # Long waits mean an exhausted quota, so move to the next model at once.
                if status not in (400, 429, 500, 503) or wait > 10 or attempt:
                    break
                await asyncio.sleep(wait)
    if status == 429:
        raise LLMError("The assistant is busy. Please try again in a minute.")
    if status is None:
        raise LLMError("The assistant did not respond in time.")
    raise LLMError("The assistant could not process that request.")
