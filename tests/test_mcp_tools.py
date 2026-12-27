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


def test_mcp_tools_publish_typed_input_schemas_and_descriptions(server):
    token = signup(server)

    async def run():
        async with streamablehttp_client(
            f"{server}/mcp", headers={"Authorization": f"Bearer {token}"}
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = {tool.name: tool for tool in (await session.list_tools()).tools}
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
                assert expected <= tools.keys()
                for name in expected:
                    schema = tools[name].inputSchema
                    assert schema["type"] == "object"
                    assert isinstance(schema.get("properties"), dict)
                    assert tools[name].description
                assert "restaurant_id" in tools["get_menu"].inputSchema["properties"]
                assert "dish_id" in tools["add_to_cart"].inputSchema["properties"]
                assert "quantity" in tools["update_cart_item"].inputSchema["properties"]
                assert "confirmation_id" in tools["place_order"].inputSchema["properties"]
                assert "order_id" in tools["track_order"].inputSchema["properties"]
                assert "order_id" in tools["cancel_order"].inputSchema["properties"]

    asyncio.run(run())


def test_mcp_rejects_invalid_tool_arguments(server):
    token = signup(server)

    async def run():
        async with streamablehttp_client(
            f"{server}/mcp", headers={"Authorization": f"Bearer {token}"}
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                invalid_cart = await session.call_tool(
                    "add_to_cart", {"dish_id": "D0001", "quantity": 0}
                )
                assert invalid_cart.isError
                invalid_diet = await session.call_tool("search_restaurants", {"diet": "carnivore"})
                assert invalid_diet.isError

    asyncio.run(run())
