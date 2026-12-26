"""Authenticated client for Twiggy Genie's own MCP endpoint."""

import json

from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.config import settings


class MCPAgentClient:
    def __init__(self, token: str, url: str | None = None):
        self.token = token
        self.url = url or settings.mcp_base_url

    async def list_tools(self):
        async with streamablehttp_client(
            self.url, headers={"Authorization": f"Bearer {self.token}"}
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.list_tools()
                return result.tools

    async def call_tool(self, name: str, arguments: dict):
        async with streamablehttp_client(
            self.url, headers={"Authorization": f"Bearer {self.token}"}
        ) as (read_stream, write_stream, _):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()
                result = await session.call_tool(name, arguments)
                if result.isError:
                    raise RuntimeError(self._text_result(result))
                if result.structuredContent is not None:
                    return result.structuredContent
                return json.loads(self._text_result(result))

    @staticmethod
    def _text_result(result):
        return "\n".join(
            item.text for item in result.content if getattr(item, "text", None)
        )
