import asyncio
import json
import socket
import threading
import time
from uuid import uuid4

import httpx
import uvicorn
from fastapi.testclient import TestClient
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.clock import current_time
from app.config import Settings
from app.main import app

client = TestClient(app)


def signup_token():
    response = client.post(
        "/api/auth/signup",
        json={
            "email": f"{uuid4()}@example.com",
            "password": "securepass123",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": [],
            "budget": 100000,
        },
    )
    assert response.status_code == 201, response.text
    return response.json()["token"]


def available_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def tool_data(result):
    if result.structuredContent is not None:
        return result.structuredContent
    return json.loads(result.content[0].text)


def test_render_hostname_is_allowed():
    configured = Settings(render_external_hostname="demo.onrender.com")
    assert "demo.onrender.com" in configured.mcp_hosts
    assert "https://demo.onrender.com" in configured.mcp_origins


def test_sdk_client_auth_tools_and_order_lifecycle(monkeypatch):
    # conftest freezes the REST clock; MCP tools need the same fixed opening hour.
    frozen = app.dependency_overrides[current_time]
    monkeypatch.setattr("app.mcp.current_time", frozen)
    token = signup_token()
    port = available_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}/mcp"

    for _ in range(50):
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.1):
                break
        except OSError:
            time.sleep(0.1)
    else:
        server.should_exit = True
        raise RuntimeError("MCP integration server did not start")

    stateless = httpx.post(
        url,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/json, text/event-stream",
        },
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-03-26",
                "capabilities": {},
                "clientInfo": {"name": "test", "version": "1"},
            },
        },
    )
    assert "mcp-session-id" not in stateless.headers

    for headers in ({}, {"Authorization": "Bearer invalid-token"}):
        assert httpx.post(url, headers=headers, json={}).status_code == 401

    async def run_sdk_flow():
        async with streamablehttp_client(url, headers={"Authorization": f"Bearer {token}"}) as (
            read_stream,
            write_stream,
            _,
        ):
            async with ClientSession(read_stream, write_stream) as session:
                await session.initialize()

                # A second user must never inherit this user's identity.
                other = {"Authorization": f"Bearer {signup_token()}"}
                async with streamablehttp_client(url, headers=other) as (other_in, other_out, _):
                    async with ClientSession(other_in, other_out) as other_session:
                        await other_session.initialize()
                        await session.call_tool("add_to_cart", {"dish_id": "D0001"})
                        theirs = await other_session.call_tool("view_cart", {})
                        assert tool_data(theirs)["items"] == []

                listed = await session.list_tools()
                expected = {
                    "search_restaurants",
                    "get_menu",
                    "add_to_cart",
                    "view_cart",
                    "preview_order",
                    "place_order",
                    "track_order",
                    "cancel_order",
                }
                assert {tool.name for tool in listed.tools} == expected
                assert all(tool.inputSchema for tool in listed.tools)
                assert all(tool.outputSchema for tool in listed.tools)

                added = await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 1})
                assert not added.isError

                previewed = await session.call_tool("preview_order", {})
                assert not previewed.isError
                confirmation_id = tool_data(previewed)["confirmation_id"]

                placed = await session.call_tool(
                    "place_order", {"confirmation_id": confirmation_id}
                )
                assert not placed.isError
                order_id = tool_data(placed)["id"]

                tracked = await session.call_tool("track_order", {"order_id": order_id})
                assert not tracked.isError
                cancelled = await session.call_tool("cancel_order", {"order_id": order_id})
                assert not cancelled.isError

    try:
        asyncio.run(run_sdk_flow())
    finally:
        server.should_exit = True
        thread.join(timeout=5)
