from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout
from datetime import timedelta
from uuid import uuid4

import pytest
from conftest import LUNCH_TIME
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.clock import current_time
from app.db.models import User
from app.db.session import SessionLocal
from app.main import app
from app.services.commerce import place_order

client = TestClient(app)


def signup(city="Bengaluru", allergens=()):
    return client.post(
        "/api/auth/signup",
        json={
            "email": f"{uuid4()}@example.com",
            "password": "securepass123",
            "city": city,
            "allergens": list(allergens),
        },
    )


def auth_for(response):
    return {"Authorization": f"Bearer {response.json()['token']}"}


def add_dish(headers):
    return client.post("/api/cart/items", headers=headers, json={"dish_id": "D0001"})


def test_closed_restaurant_rejects_cart_add():
    app.dependency_overrides[current_time] = lambda: LUNCH_TIME + timedelta(hours=12)
    assert add_dish(auth_for(signup())).status_code == 409


def test_allergens_are_normalised_and_validated():
    created = signup(allergens=["Peanuts", "Tree Nut", "peanut"])
    assert created.json()["profile"]["allergens"] == ["peanut", "tree_nut"]
    assert signup(allergens=["sesame"]).status_code == 422
    changed = client.patch(
        "/api/auth/profile", headers=auth_for(created), json={"allergens": ["EGGS"]}
    )
    assert changed.json()["allergens"] == ["egg"]
    token_body = {"diet": "veg", "city": "Pune", "allergens": ["nuts"]}
    assert client.post("/api/eval/token", json=token_body).status_code == 422


def test_cannot_order_from_another_city():
    assert add_dish(auth_for(signup("Hyderabad"))).status_code == 409


def test_changing_city_clears_cart():
    headers = auth_for(signup())
    assert add_dish(headers).status_code == 200
    client.patch("/api/auth/profile", headers=headers, json={"city": "Pune"})
    assert client.get("/api/cart", headers=headers).json()["items"] == []


def test_concurrent_checkout_creates_one_order():
    created = signup()
    headers = auth_for(created)
    assert add_dish(headers).status_code == 200
    user_id = created.json()["profile"]["id"]

    # Get confirmation ID
    preview = client.post("/api/orders/preview", headers=headers, json={})
    assert preview.status_code == 200
    confirmation_id = preview.json()["confirmation_id"]

    def second_checkout():
        with SessionLocal() as session:
            place_order(session, session.get(User, user_id), LUNCH_TIME, confirmation_id)
            session.commit()

    with ThreadPoolExecutor(max_workers=1) as pool, SessionLocal() as first:
        place_order(first, first.get(User, user_id), LUNCH_TIME, confirmation_id)
        second = pool.submit(second_checkout)
        with pytest.raises(FutureTimeout):
            second.result(timeout=0.5)
        first.commit()
        with pytest.raises(HTTPException) as error:
            second.result(timeout=5)

    assert error.value.status_code == 400
    assert len(client.get("/api/orders", headers=headers).json()) == 1
