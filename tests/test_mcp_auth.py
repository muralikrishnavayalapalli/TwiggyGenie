import asyncio
import hashlib
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client

from app.db.models import AuthToken
from app.db.session import SessionLocal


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


def test_mcp_cart_and_order_access_are_isolated_per_user(server):
    token_a, token_b = signup(server), signup(server)

    async def run():
        async with streamablehttp_client(
            f"{server}/mcp", headers={"Authorization": f"Bearer {token_a}"}
        ) as (read_a, write_a, _):
            async with ClientSession(read_a, write_a) as user_a:
                await user_a.initialize()
                assert not (await user_a.call_tool("add_to_cart", {"dish_id": "D0001"})).isError
                preview = await user_a.call_tool("preview_order", {})
                order = await user_a.call_tool(
                    "place_order", {"confirmation_id": preview.structuredContent["confirmation_id"]}
                )
                order_id = order.structuredContent["id"]
                async with streamablehttp_client(
                    f"{server}/mcp", headers={"Authorization": f"Bearer {token_b}"}
                ) as (read_b, write_b, _):
                    async with ClientSession(read_b, write_b) as user_b:
                        await user_b.initialize()
                        cart = await user_b.call_tool("view_cart", {})
                        assert cart.structuredContent["items"] == []
                        tracked = await user_b.call_tool("track_order", {"order_id": order_id})
                        assert tracked.isError
                        cancelled = await user_b.call_tool("cancel_order", {"order_id": order_id})
                        assert cancelled.isError

    asyncio.run(run())


def test_mcp_rejects_expired_bearer_token(server):
    token = signup(server)
    with SessionLocal() as session:
        row = session.get(AuthToken, hashlib.sha256(token.encode()).hexdigest())
        assert row is not None
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
        session.commit()
    response = httpx.post(
        f"{server}/mcp",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {},
        },
        timeout=10,
    )
    assert response.status_code == 401
