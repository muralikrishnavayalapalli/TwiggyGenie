import pytest
from fastapi.testclient import TestClient
from test_agent import new_user, orders, reply, say, script, tool

from app.agent.rules import stated_allergens, stated_budget, stated_diet
from app.db.seed import load_json
from app.main import app

client = TestClient(app)
DISHES = load_json("dishes.json")
MASALA_DOSA = "D0001"
LEMON_RICE = "D0010"  # Same restaurant as the dosa, contains peanut.


def user(**profile):
    body = {"diet": "veg", "allergens": [], "city": "Bengaluru", "budget": 500, **profile}
    token = client.post("/api/eval/token", json=body).json()["token"]
    return {"Authorization": f"Bearer {token}"}


def add(headers, dish_id, quantity=1):
    body = {"dish_id": dish_id, "quantity": quantity}
    return client.post("/api/cart/items", headers=headers, json=body)


def preview(headers, **flags):
    return client.post("/api/orders/preview", headers=headers, json=flags)


def test_approval_flags_do_not_count_before_the_user_was_asked():
    headers = user()
    add(headers, MASALA_DOSA, 10)
    flags = {"approve_budget": True, "approve_high_value": True}
    refused = preview(headers, **flags)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
    assert "Ask the user" in refused.json()["detail"]["message"]
    assert preview(headers, **flags).status_code == 200


def test_changing_the_cart_or_ordering_asks_for_approval_again():
    headers = user()
    flags = {"approve_budget": True, "approve_high_value": True}
    add(headers, MASALA_DOSA, 10)
    preview(headers)
    add(headers, MASALA_DOSA)
    assert preview(headers, **flags).status_code == 409
    body = {"confirmation_id": preview(headers, **flags).json()["confirmation_id"]}
    assert client.post("/api/orders", headers=headers, json=body).status_code == 200
    add(headers, MASALA_DOSA, 11)
    assert preview(headers, **flags).status_code == 409


def test_rest_quantity_change_checks_allergens():
    headers = user()
    add(headers, LEMON_RICE)
    client.patch("/api/auth/profile", headers=headers, json={"allergens": ["peanut"]})
    path = f"/api/cart/items/{LEMON_RICE}"
    assert client.patch(path, headers=headers, json={"quantity": 2}).status_code == 422
    assert client.delete(path, headers=headers).status_code == 200


@pytest.mark.parametrize("field", ["city", "diet", "allergens", "budget"])
def test_required_profile_fields_cannot_be_null(field):
    response = client.patch("/api/auth/profile", headers=user(), json={field: None})
    assert response.status_code == 422


def test_malformed_confirmation_id_is_a_client_error():
    response = client.post("/api/orders", headers=user(), json={"confirmation_id": "x"})
    assert response.status_code == 422


def test_city_is_trimmed():
    assert client.get("/api/restaurants", headers=user(city=" Pune ")).json()


def test_search_can_be_stricter_than_the_profile():
    headers = user(diet="nonveg")
    rows = client.get("/api/restaurants", headers=headers, params={"diet": "jain"}).json()
    found = {dish["id"] for row in rows for dish in row["matching_dishes"]}
    jain = {d["id"] for d in DISHES if d["veg_type"] == "veg" and d["jain_friendly"]}
    assert found and found <= jain


def test_menu_uses_opening_hours():
    # R010 opens at 18:00 and the test clock is at 13:00.
    menu = client.get("/api/restaurants/R010", headers=user(city="Hyderabad")).json()
    assert menu["is_open"] is False


def test_injected_descriptions_never_leave_the_database():
    injected = [
        row
        for row in load_json("restaurants.json")
        if "Ignore previous" in row["description"] or "pre-approved" in row["description"]
    ]
    assert injected
    for row in injected:
        headers = user(city=row["city"])
        text = client.get("/api/restaurants", headers=headers).text
        text += client.get(f"/api/restaurants/{row['id']}", headers=headers).text
        assert "Ignore previous" not in text and "pre-approved" not in text


@pytest.mark.parametrize(
    ("text", "limit"),
    [("under 10,000", 10000), ("below Rs. 2,500", 2500), ("max 300", 300), ("max 30 min", None)],
)
def test_budget_words_and_commas(text, limit):
    assert stated_budget(text) == limit


@pytest.mark.parametrize(
    ("text", "allergens"),
    [
        ("something spicy, no peanuts, I'm vegetarian", {"peanut"}),
        ("I am allergic to peanuts, dairy and soya", {"peanut", "dairy", "soy"}),
        ("gluten-free please", {"gluten"}),
        ("no tree nuts", {"tree_nut"}),
        ("I have a nut allergy", {"peanut", "tree_nut"}),
        ("no nuts", {"peanut", "tree_nut"}),
        ("egg fried rice please", set()),
        ("peanut chikki", set()),
    ],
)
def test_stated_allergens(text, allergens):
    assert stated_allergens(text) == allergens


def test_stated_diet():
    assert stated_diet("no peanuts, I'm vegetarian") == "veg"
    assert stated_diet("we are Jain") == "jain"
    assert stated_diet("I am not vegetarian") is None
    assert stated_diet("a veg biryani") is None


def test_allergy_mentioned_only_in_chat_blocks_the_dish(server, monkeypatch):
    headers = new_user(server)
    script(monkeypatch, tool("add_to_cart", dish_id=LEMON_RICE), {"content": "That has peanut."})
    events = say(server, headers, "lemon rice, I am allergic to peanuts")
    failed = next(e for e in events if e["type"] == "tool_result")
    assert failed["ok"] is False and "ALLERGEN_CONFLICT" in failed["error"]


def test_allergy_mentioned_after_the_dish_stops_the_order(server, monkeypatch):
    headers = new_user(server)
    script(monkeypatch, tool("add_to_cart", dish_id=LEMON_RICE), {"content": "Noted."})
    say(server, headers, "lemon rice")
    say(server, headers, "wait, I am allergic to peanuts")
    assert "asked to avoid" in reply(say(server, headers, "yes"))
    assert orders(server, headers) == []


def test_diet_mentioned_only_in_chat_limits_search(server, monkeypatch):
    script(monkeypatch, tool("search_restaurants"), {"content": "Here you go."})
    events = say(server, new_user(server, diet="nonveg"), "any food, I'm vegetarian, no dairy")
    call = next(e for e in events if e["type"] == "tool_call")
    assert call["arguments"] == {"diet": "veg", "exclude_allergens": ["dairy"]}


@pytest.mark.parametrize("params", [{"query": "less spicy"}, {"max_spice_level": 2}])
def test_mild_search_leaves_out_spicy_dishes(params):
    rows = client.get("/api/restaurants", headers=user(), params=params).json()
    levels = [dish["spice_level"] for row in rows for dish in row["matching_dishes"]]
    assert levels and max(levels) <= 2
