import asyncio
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


def signup(server):
    response = httpx.post(
        f"{server}/api/auth/signup",
        json={
            "email": f"{uuid4()}@example.com",
            "password": "securepass123",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": [],
            "budget": 100000,
        },
        timeout=10,
    )
    assert response.status_code == 201, response.text
    return response.json()["token"]


def test_official_mcp_client_completes_tool_and_order_flow(server):
    token = signup(server)

    async def run():
        async with streamablehttp_client(
            f"{server}/mcp", headers={"Authorization": f"Bearer {token}"}
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                assert (await session.initialize()).serverInfo.name
                listed = await session.list_tools()
                names = {tool.name for tool in listed.tools}
                expected = {
                    "search_restaurants",
                    "get_menu",
                    "add_to_cart",
                    "update_cart_item",
                    "view_cart",
                    "preview_order",
                    "place_order",
                    "track_order",
                    "cancel_order",
                }
                assert expected <= names
                search = await session.call_tool("search_restaurants", {"query": "dosa"})
                assert not search.isError
                menu = await session.call_tool("get_menu", {"restaurant_id": "R001"})
                assert not menu.isError and menu.structuredContent["menu"]
                added = await session.call_tool("add_to_cart", {"dish_id": "D0001"})
                assert not added.isError
                assert (await session.call_tool("view_cart", {})).structuredContent["items"]
                preview = await session.call_tool("preview_order", {})
                assert not preview.isError
                order = await session.call_tool(
                    "place_order", {"confirmation_id": preview.structuredContent["confirmation_id"]}
                )
                assert not order.isError
                order_id = order.structuredContent["id"]
                tracked = await session.call_tool("track_order", {"order_id": order_id})
                assert tracked.structuredContent["id"] == order_id
                cancelled = await session.call_tool("cancel_order", {"order_id": order_id})
                assert not cancelled.isError
                assert cancelled.structuredContent["status"] == "CANCELLED"

    asyncio.run(run())


def test_mcp_endpoint_rejects_missing_and_invalid_tokens(server):
    for headers in ({}, {"Authorization": "Bearer invalid-token"}):
        response = httpx.post(
            f"{server}/mcp",
            headers=headers,
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {},
            },
            timeout=10,
        )
        assert response.status_code == 401
