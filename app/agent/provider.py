"""OpenAI-compatible chat completions client used by the Genie agent."""

import asyncio
import json

import httpx

from app.config import settings


class LLMConfigurationError(RuntimeError):
    pass


class LLMRequestError(RuntimeError):
    pass


class OpenAICompatibleClient:
    def __init__(self, *, base_url=None, api_key=None, model=None, timeout=None):
        self.base_url = (base_url if base_url is not None else settings.llm_base_url).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.llm_api_key
        self.model = model if model is not None else settings.llm_model
        self.timeout = timeout if timeout is not None else settings.llm_timeout_seconds

    async def complete(self, messages, tools):
        if not self.base_url or not self.api_key or not self.model:
            raise LLMConfigurationError("LLM provider is not configured")
        payload = {"model": self.model, "messages": messages, "tools": tools, "tool_choice": "auto"}
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    f"{self.base_url}/chat/completions", headers=headers, json=payload
                )
            response.raise_for_status()
            body = response.json()
            choice = body["choices"][0]["message"]
            return {
                "role": "assistant",
                "content": choice.get("content") or "",
                "tool_calls": choice.get("tool_calls") or [],
            }
        except httpx.TimeoutException as exc:
            raise LLMRequestError("LLM request timed out") from exc
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            if status == 429:
                raise LLMRequestError("LLM provider rate limit reached") from exc
            raise LLMRequestError(f"LLM provider returned HTTP {status}") from exc
        except (\n            httpx.HTTPError, KeyError, IndexError, TypeError, ValueError, json.JSONDecodeError\n        ) as exc:
            raise LLMRequestError("LLM provider response was invalid") from exc
