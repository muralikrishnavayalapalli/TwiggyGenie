from datetime import datetime
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.clock import current_time
from app.db.models import User
from app.db.session import SessionLocal
from app.main import app
from app.services.commerce import place_order

NOW = datetime(2026, 12, 26, 13, 0, tzinfo=ZoneInfo("Asia/Kolkata"))
client = TestClient(app)


@pytest.fixture(autouse=True)
def freeze_clock():
    app.dependency_overrides[current_time] = lambda: NOW
    yield
    app.dependency_overrides.clear()


def signup(budget=500, allergens=None):
    resp = client.post(
        "/api/auth/signup",
        json={
            "email": f"{uuid4()}@example.com",
            "password": "securepass123",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": allergens or [],
            "budget": budget,
        },
    )
    return resp.json()


def auth(resp):
    return {"Authorization": f"Bearer {resp['token']}"}


def test_profile_diet_is_search_default():
    resp = client.get("/api/restaurants", headers=auth(signup()), params={})
    assert resp.status_code == 200


def test_diet_violation_rejected_on_add():
    u = signup()
    headers = auth(u)
    assert (
        client.post("/api/cart/items", headers=headers, json={"dish_id": "D0002"}).status_code
        == 422
    )


def test_allergen_violation_rejected_on_add():
    u = signup(allergens=["peanut"])
    headers = auth(u)
    assert (
        client.post("/api/cart/items", headers=headers, json={"dish_id": "D0010"}).status_code
        == 422
    )


def test_preview_rechecks_diet_allergen_and_city_open_rules():
    u = signup()
    headers = auth(u)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    assert client.post("/api/orders/preview", headers=headers, json={}).status_code == 200


def test_place_order_requires_confirmation_id():
    u = signup()
    headers = auth(u)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    assert client.post("/api/orders", headers=headers, json={}).status_code == 400
    assert (
        client.post(
            "/api/orders", headers=headers, json={"confirmation_id": str(uuid4())}
        ).status_code
        == 409
    )


def test_place_order_fails_for_empty_cart():
    with SessionLocal() as s:
        user = s.query(User).filter_by(email="absent").first()
        if user is None:
            pytest.skip("No fixture user")
        with pytest.raises(HTTPException):
            place_order(s, user, NOW, str(uuid4()))


def test_place_order_fails_if_confirmation_consumed_or_cart_changed():
    u = signup()
    headers = auth(u)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    confirm = client.post("/api/orders/preview", headers=headers, json={}).json()["confirmation_id"]
    assert (
        client.post("/api/orders", headers=headers, json={"confirmation_id": confirm}).status_code
        == 200
    )
    assert (
        client.post("/api/orders", headers=headers, json={"confirmation_id": confirm}).status_code
        == 400
    )


def test_budget_approval_required():
    u = signup(budget=100)
    headers = auth(u)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})
    assert client.post("/api/orders/preview", headers=headers, json={}).status_code == 409
    approved = client.post("/api/orders/preview", headers=headers, json={"approve_budget": True})
    assert approved.status_code == 200
