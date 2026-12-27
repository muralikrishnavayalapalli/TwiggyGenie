from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def signup(city="Bengaluru", budget=500):
    return client.post(
        "/api/auth/signup",
        json={
            "email": f"{uuid4()}@example.com",
            "password": "securepass123",
            "city": city,
            "diet": "veg",
            "allergens": [],
            "budget": budget,
        },
    )


def headers(token):
    return {"Authorization": f"Bearer {token}"}


def test_signup_login_profile_and_eval_token():
    created = signup()
    assert created.status_code == 201
    payload = created.json()
    assert payload["token_type"] == "bearer"
    assert client.get("/api/auth/profile", headers=headers(payload["token"])).status_code == 200
    login = client.post(
        "/api/auth/login", json={"email": payload["profile"]["email"], "password": "securepass123"}
    )
    assert login.status_code == 200
    changed = client.patch(
        "/api/auth/profile",
        headers=headers(payload["token"]),
        json={"budget": 850, "address": "Test road"},
    )
    assert changed.json()["budget"] == 850
    eval_response = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Hyderabad", "budget": 500},
    )
    assert eval_response.status_code == 200
    assert (
        client.get("/api/auth/profile", headers=headers(eval_response.json()["token"])).json()[
            "city"
        ]
        == "Hyderabad"
    )


def test_search_menu_cart_order_and_restart_safe_status():
    user = signup(budget=100000).json()
    auth = headers(user["token"])
    assert client.get("/api/restaurants?city=Bengaluru", headers=auth).status_code == 200
    menu = client.get("/api/restaurants/R001", headers=auth).json()
    assert menu["menu"]
    added = client.post("/api/cart/items", headers=auth, json={"dish_id": "D0001", "quantity": 2})
    assert added.status_code == 200
    assert added.json()["total"] == 686
    preview = client.post("/api/orders/preview", headers=auth, json={})
    assert preview.status_code == 200
    confirmation_id = preview.json()["confirmation_id"]
    order = client.post(
        "/api/orders", headers=auth, json={"confirmation_id": confirmation_id}
    ).json()
    assert order["status"] == "PLACED"
    assert client.get(f"/api/orders/{order['id']}", headers=auth).json()["status"] in {
        "PLACED",
        "ACCEPTED",
        "PREPARING",
        "OUT_FOR_DELIVERY",
        "DELIVERED",
    }
    assert client.get("/api/cart", headers=auth).json()["total"] == 0


def test_user_cannot_read_or_change_another_users_cart_or_order():
    user_a, user_b = signup().json(), signup().json()
    auth_a, auth_b = headers(user_a["token"]), headers(user_b["token"])
    client.post("/api/cart/items", headers=auth_b, json={"dish_id": "D0001", "quantity": 1})
    preview = client.post("/api/orders/preview", headers=auth_b, json={})
    assert preview.status_code == 200
    confirmation_id = preview.json()["confirmation_id"]
    order_b = client.post(
        "/api/orders", headers=auth_b, json={"confirmation_id": confirmation_id}
    ).json()
    assert client.get("/api/cart", headers=auth_a).json()["items"] == []
    assert (
        client.patch("/api/cart/items/D0001", headers=auth_a, json={"quantity": 7}).status_code
        == 404
    )
    assert client.delete("/api/cart/items/D0001", headers=auth_a).status_code == 404
    assert client.get(f"/api/orders/{order_b['id']}", headers=auth_a).status_code == 404
    assert client.post(f"/api/orders/{order_b['id']}/cancel", headers=auth_a).status_code == 404
    assert client.get(f"/api/orders/{order_b['id']}", headers=auth_b).status_code == 200


def test_checkout_requires_items():
    auth = headers(signup().json()["token"])
    assert client.post("/api/orders", headers=auth).status_code == 400
    assert client.get("/api/cart", headers=auth).status_code == 200


def test_search_ignores_taste_words_uses_profile_city_and_spice_default():
    auth = headers(signup(city="Hyderabad", budget=100000).json()["token"])
    results = client.get(
        "/api/restaurants?city=Bengaluru&query=something%20spicy%20food", headers=auth
    )
    assert results.status_code == 200
    assert results.json()
    assert all(row["city"] == "Hyderabad" for row in results.json())
    spicy = client.get("/api/restaurants?query=spicy", headers=auth).json()
    assert spicy
    for row in spicy:
        menu = client.get(f"/api/restaurants/{row['id']}", headers=auth).json()["menu"]
        assert any(d["spice_level"] >= 3 for d in menu)
