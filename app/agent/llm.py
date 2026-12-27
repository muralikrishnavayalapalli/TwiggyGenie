import asyncio
import logging

import httpx

from app.config import settings

logger = logging.getLogger(__name__)


class LLMError(Exception):
    pass


async def complete(messages: list[dict], tools: list[dict]) -> dict:
    if not settings.llm_api_key:
        raise LLMError("The assistant is not configured yet.")
    payload = {"model": settings.llm_model, "messages": messages, "tools": tools, "temperature": 0}
    headers = {"Authorization": f"Bearer {settings.llm_api_key.strip()}"}
    url = f"{settings.llm_base_url.strip().rstrip('/')}/chat/completions"
    async with httpx.AsyncClient(timeout=45) as client:
        for attempt in range(3):
            try:
                response = await client.post(url, json=payload, headers=headers)
            except httpx.HTTPError as error:
                raise LLMError("The assistant did not respond in time.") from error
            if response.status_code == 200:
                data = response.json()
                return {**data["choices"][0]["message"], "usage": data.get("usage")}
            logger.warning("LLM returned %s: %s", response.status_code, response.text[:500])
            # Rate limits and malformed tool calls are usually fine on a second try.
            if response.status_code not in (400, 429, 500, 503) or attempt == 2:
                break
            wait = float(response.headers.get("retry-after", 2))
            # A long wait means an hourly or daily quota, so retrying now cannot help.
            if wait > 60:
                break
            await asyncio.sleep(min(wait, 20))
    if response.status_code == 429:
        raise LLMError("The assistant is busy. Please try again in a minute.")
    raise LLMError("The assistant could not process that request.")
