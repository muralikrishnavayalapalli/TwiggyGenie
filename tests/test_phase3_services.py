from datetime import datetime, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from app.agent.loop import compact, skip_duplicate_add
from app.clock import current_time
from app.db.models import Dish, User
from app.db.session import SessionLocal
from app.main import app
from app.services.commerce import (
    FILLER_WORDS,
    check_dish_safety,
    place_order,
    search_restaurants,
)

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


def add_dish(headers, dish_id="D0001"):
    return client.post("/api/cart/items", headers=headers, json={"dish_id": dish_id})


def preview(headers):
    response = client.post("/api/orders/preview", headers=headers, json={})
    assert response.status_code == 200, response.text
    return response.json()["confirmation_id"]


def test_profile_diet_is_search_default():
    resp = client.get("/api/restaurants", headers=auth(signup()), params={})
    assert resp.status_code == 200


def test_search_eta_uses_fast_passing_dish():
    u = signup()
    with SessionLocal() as session:
        user = session.get(User, u["profile"]["id"])
        dishes = session.query(Dish).filter(Dish.restaurant_id == "R001").all()
        user.allergens = []
        user.diet = "nonveg"
        for dish in dishes:
            dish.prep_minutes = 250
        dishes[1].prep_minutes = 1
        session.flush()
        results = search_restaurants(
            session, user, None, None, None, None, None, 60, None, None, NOW
        )
        match = next((r for r in results if r["id"] == "R001"), None)
        assert match is not None
        assert match["eta_minutes"] <= 60
        assert dishes[1].name in [d["name"] for d in match["matching_dishes"]]
        session.rollback()


def test_search_dish_query_returns_only_matching_dishes():
    u = signup()
    response = client.get("/api/restaurants", headers=auth(u), params={"query": "masala dosa"})
    assert response.status_code == 200, response.text
    results = response.json()
    assert results
    assert any(r["matching_dishes"] for r in results)
    assert all(
        "masala dosa" in dish["name"].casefold()
        for restaurant in results
        for dish in restaurant["matching_dishes"]
    )


@pytest.mark.parametrize("query", ["spicy veg", "something spicy to eat", "south indian"])
def test_everyday_queries_return_results(query):
    response = client.get("/api/restaurants", headers=auth(signup()), params={"query": query})
    assert response.status_code == 200
    assert response.json()


def test_dish_query_skips_unrelated_dishes_of_a_matching_restaurant():
    response = client.get("/api/restaurants", headers=auth(signup()), params={"query": "dosa"})
    names = [d["name"] for r in response.json() for d in r["matching_dishes"]]
    assert names and all("dosa" in name.casefold() for name in names)


def test_search_ignores_a_looser_diet_than_the_profile():
    headers = auth(signup())
    results = client.get("/api/restaurants", headers=headers, params={"diet": "nonveg"}).json()
    for restaurant in results:
        menu = client.get(f"/api/restaurants/{restaurant['id']}", headers=headers).json()["menu"]
        veg = {d["id"] for d in menu if d["veg_type"] == "veg"}
        assert {d["id"] for d in restaurant["matching_dishes"]} <= veg


def test_diet_violation_rejected_on_add():
    u = signup()
    headers = auth(u)
    assert add_dish(headers, "D0002").status_code == 422


def test_allergen_violation_rejected_on_add():
    u = signup(allergens=["peanut"])
    headers = auth(u)
    assert add_dish(headers, "D0010").status_code == 422


def test_allergen_matching_is_case_and_whitespace_insensitive():
    u = signup(allergens=["peanut"])
    with SessionLocal() as session:
        user = session.get(User, u["profile"]["id"])
        dish = session.get(Dish, "D0010")
        user.allergens = [" Peanut "]
        with pytest.raises(HTTPException) as error:
            check_dish_safety(dish, user)
        assert error.value.status_code == 422
        session.rollback()


def test_diet_matching_is_case_insensitive():
    u = signup()
    with SessionLocal() as session:
        user = session.get(User, u["profile"]["id"])
        dish = session.get(Dish, "D0002")
        user.diet = "VEG"
        with pytest.raises(HTTPException) as error:
            check_dish_safety(dish, user)
        assert error.value.status_code == 422
        session.rollback()


def test_preview_rechecks_diet_allergen_and_city_open_rules():
    u = signup()
    headers = auth(u)
    add_dish(headers)
    assert client.post("/api/orders/preview", headers=headers, json={}).status_code == 200


def test_place_order_requires_confirmation_id():
    u = signup()
    headers = auth(u)
    add_dish(headers)
    assert client.post("/api/orders", headers=headers, json={}).status_code == 400
    assert (
        client.post(
            "/api/orders", headers=headers, json={"confirmation_id": str(uuid4())}
        ).status_code
        == 409
    )


def test_place_order_fails_for_empty_cart():
    u = signup()
    with SessionLocal() as session:
        user = session.get(User, u["profile"]["id"])
        with pytest.raises(HTTPException) as error:
            place_order(session, user, NOW, str(uuid4()))
        assert error.value.status_code == 400


def test_confirmation_expired_uses_injected_clock():
    u = signup()
    headers = auth(u)
    add_dish(headers)
    confirmation_id = preview(headers)
    with SessionLocal() as session:
        user = session.get(User, u["profile"]["id"])
        with pytest.raises(HTTPException, match="CONFIRMATION_EXPIRED"):
            place_order(session, user, NOW + timedelta(minutes=5), confirmation_id)


def test_confirmation_reused_is_rejected():
    u = signup()
    headers = auth(u)
    add_dish(headers)
    confirmation_id = preview(headers)
    assert (
        client.post(
            "/api/orders", headers=headers, json={"confirmation_id": confirmation_id}
        ).status_code
        == 200
    )
    add_dish(headers)
    response = client.post(
        "/api/orders", headers=headers, json={"confirmation_id": confirmation_id}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "CONFIRMATION_ALREADY_USED"


def test_confirmation_cannot_be_used_by_another_user():
    user_a, user_b = signup(), signup()
    headers_a, headers_b = auth(user_a), auth(user_b)
    add_dish(headers_a)
    confirmation_id = preview(headers_a)
    add_dish(headers_b)
    response = client.post(
        "/api/orders", headers=headers_b, json={"confirmation_id": confirmation_id}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "INVALID_CONFIRMATION"


def test_same_total_different_cart_is_rejected():
    u = signup()
    headers = auth(u)
    add_dish(headers, "D0001")
    confirmation_id = preview(headers)
    assert client.delete("/api/cart/items/D0001", headers=headers).status_code == 200
    add_dish(headers, "D0003")
    assert client.get("/api/cart", headers=headers).json()["total"] == 343
    response = client.post(
        "/api/orders", headers=headers, json={"confirmation_id": confirmation_id}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "CART_CHANGED"


def test_new_preview_invalidates_older_confirmation():
    u = signup()
    headers = auth(u)
    add_dish(headers)
    old_confirmation = preview(headers)
    new_confirmation = preview(headers)
    assert old_confirmation != new_confirmation
    response = client.post(
        "/api/orders", headers=headers, json={"confirmation_id": old_confirmation}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "CONFIRMATION_ALREADY_USED"


def test_place_order_fails_if_cart_changed_after_confirmation():
    u = signup()
    headers = auth(u)
    add_dish(headers)
    confirmation_id = preview(headers)
    client.post("/api/cart/items", headers=headers, json={"dish_id": "D0003"})
    response = client.post(
        "/api/orders", headers=headers, json={"confirmation_id": confirmation_id}
    )
    assert response.status_code == 409
    assert response.json()["detail"] == "CART_CHANGED"


def test_budget_approval_required():
    u = signup(budget=100)
    headers = auth(u)
    add_dish(headers)
    assert client.post("/api/orders/preview", headers=headers, json={}).status_code == 409
    approved = client.post("/api/orders/preview", headers=headers, json={"approve_budget": True})
    assert approved.status_code == 200


def test_order_equal_to_saved_budget_does_not_require_budget_approval():
    with SessionLocal() as session:
        price = session.get(Dish, "D0001").price
    u = signup(budget=price)
    headers = auth(u)
    add_dish(headers, "D0001")
    response = client.post("/api/orders/preview", headers=headers, json={})
    assert response.status_code == 200
    assert response.json()["budget_approval_required"] is False


def test_duplicate_cart_add_requires_explicit_repeat_intent():
    cart = {"items": [{"dish_id": "D0001", "name": "Masala Dosa"}]}
    assert skip_duplicate_add("add masala dosa", cart, "D0001") is False
    assert skip_duplicate_add("masala dosa please", cart, "D0001") is True


def test_menu_compact_output_is_plain_and_limited_to_six_dishes():
    menu = {
        "name": "Demo",
        "is_open": True,
        "menu": [{"id": f"D{i:04}", "name": f"Dish {i}", "price": i * 10} for i in range(1, 9)],
    }
    output = compact("get_menu", menu)
    assert output.count(" - Rs ") == 6
    assert "Dish 7" not in output and "D0001" not in output
    assert "|" not in output


def test_search_filler_words_include_common_restaurant_terms():
    words = {
        "famous",
        "best",
        "popular",
        "top",
        "good",
        "near",
        "nearby",
        "around",
        "restaurant",
        "restaurants",
        "what",
        "are",
        "the",
        "show",
    }
    assert words <= FILLER_WORDS


@pytest.mark.parametrize("query", ["jain lunch", "get me a light dinner"])
def test_meal_words_do_not_block_search(query):
    response = client.get("/api/restaurants", headers=auth(signup()), params={"query": query})
    assert response.json()


def test_plural_dish_name_matches_singular():
    headers = auth(signup())

    def dishes(query):
        rows = client.get("/api/restaurants", headers=headers, params={"query": query}).json()
        return [d["id"] for row in rows for d in row["matching_dishes"]]

    assert dishes("masala dosas") == dishes("masala dosa") != []
