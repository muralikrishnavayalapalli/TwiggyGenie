import asyncio
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client


def signup(server, budget=100000):
    response = httpx.post(
        f"{server}/api/auth/signup",
        json={
            "email": f"{uuid4()}@example.com",
            "password": "securepass123",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": [],
            "budget": budget,
        },
        timeout=10,
    )
    assert response.status_code == 201, response.text
    return response.json()["token"]


def test_confirmation_is_user_bound_single_use_and_required(server):
    token_a, token_b = signup(server), signup(server)

    async def run():
        async with streamablehttp_client(
            f"{server}/mcp", headers={"Authorization": f"Bearer {token_a}"}
        ) as (read_a, write_a, _):
            async with ClientSession(read_a, write_a) as user_a:
                await user_a.initialize()
                assert not (await user_a.call_tool("add_to_cart", {"dish_id": "D0001"})).isError
                missing = await user_a.call_tool("place_order", {"confirmation_id": str(uuid4())})
                assert missing.isError
                preview = await user_a.call_tool("preview_order", {})
                confirmation_id = preview.structuredContent["confirmation_id"]
                async with streamablehttp_client(
                    f"{server}/mcp", headers={"Authorization": f"Bearer {token_b}"}
                ) as (read_b, write_b, _):
                    async with ClientSession(read_b, write_b) as user_b:
                        await user_b.initialize()
                        foreign = await user_b.call_tool(
                            "place_order", {"confirmation_id": confirmation_id}
                        )
                        assert foreign.isError
                placed = await user_a.call_tool("place_order", {"confirmation_id": confirmation_id})
                assert not placed.isError
                replay = await user_a.call_tool("place_order", {"confirmation_id": confirmation_id})
                assert replay.isError

    asyncio.run(run())


def test_budget_and_high_value_approvals_are_enforced_by_mcp(server):
    token = signup(server, budget=100)

    async def run():
        async with streamablehttp_client(
            f"{server}/mcp", headers={"Authorization": f"Bearer {token}"}
        ) as (read, write, _):
            async with ClientSession(read, write) as session:
                await session.initialize()
                await session.call_tool("add_to_cart", {"dish_id": "D0001", "quantity": 10})
                assert (await session.call_tool("preview_order", {})).isError
                approved = await session.call_tool(
                    "preview_order", {"approve_budget": True, "approve_high_value": True}
                )
                assert not approved.isError
                placed = await session.call_tool(
                    "place_order",
                    {"confirmation_id": approved.structuredContent["confirmation_id"]},
                )
                assert not placed.isError

    asyncio.run(run())
