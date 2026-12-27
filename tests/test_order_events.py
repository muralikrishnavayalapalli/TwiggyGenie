import json
from datetime import timedelta

import httpx
import pytest
from conftest import LUNCH_TIME
from test_agent import new_user, orders, reply, say, script, tool

from app.db.session import engine


@pytest.fixture
def placed(server, monkeypatch):
    headers = new_user(server)
    script(monkeypatch, tool("add_to_cart", dish_id="D0001"))
    say(server, headers, "a masala dosa")
    say(server, headers, "yes")
    return headers, orders(server, headers)[0]["id"]


def test_status_changes_are_pushed_until_delivery(server, monkeypatch, placed):
    headers, order_id = placed
    minutes = iter([0, 0, 2, 5, 20, 31])
    monkeypatch.setattr("app.api.orders.STATUS_CHECK_SECONDS", 0)
    monkeypatch.setattr(
        "app.api.orders.current_time", lambda: LUNCH_TIME + timedelta(minutes=next(minutes))
    )
    text = httpx.get(f"{server}/api/orders/{order_id}/events", headers=headers, timeout=30).text
    seen = [json.loads(p[6:])["status"] for p in text.split("\n\n") if p.startswith("data: ")]
    assert seen == ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]


def test_another_user_cannot_follow_the_order(server, placed):
    url = f"{server}/api/orders/{placed[1]}/events"
    assert httpx.get(url, headers=new_user(server), timeout=30).status_code == 404
    assert httpx.get(url, timeout=30).status_code == 401


def test_chat_holds_no_database_connection_while_the_model_thinks(server, monkeypatch):
    held = []

    async def fake(messages, tools):
        held.append(engine.pool.checkedout())
        return {"content": "Hello."}

    headers = new_user(server)
    monkeypatch.setattr("app.agent.loop.complete", fake)
    assert reply(say(server, headers, "hello")) == "Hello."
    assert held == [0]
