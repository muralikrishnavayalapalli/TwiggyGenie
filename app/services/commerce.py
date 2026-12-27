import hashlib
import json
import math
import re
from datetime import time, timedelta
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db.models import Cart, CartItem, Dish, Order, OrderConfirmation, OrderItem, Restaurant

CITY_CENTERS = {
    "Bengaluru": (12.9716, 77.5946),
    "Mumbai": (19.0760, 72.8777),
    "Delhi": (28.6139, 77.2090),
    "Hyderabad": (17.3850, 78.4867),
    "Pune": (18.5204, 73.8567),
    "Chennai": (13.0827, 80.2707),
}
STAGES = (
    ("PLACED", 0),
    ("ACCEPTED", 60),
    ("PREPARING", 180),
    ("OUT_FOR_DELIVERY", 900),
    ("DELIVERED", 1800),
)
CONFIRMATION_TTL = timedelta(minutes=5)


def haversine_km(lat1, lng1, lat2, lng2):
    radius = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = math.radians(lat2 - lat1), math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def delivery_point(user):
    if user.address_lat is not None and user.address_lng is not None:
        return user.address_lat, user.address_lng
    return CITY_CENTERS.get(user.city, CITY_CENTERS["Hyderabad"])


def eta_minutes(restaurant, user, prep):
    lat, lng = delivery_point(user)
    km = haversine_km(restaurant.lat, restaurant.lng, lat, lng)
    return prep + math.ceil(km * settings.road_factor / settings.delivery_speed_kmh * 60)


def is_open_now(restaurant, now):
    if not restaurant.is_open:
        return False
    local = now.astimezone(ZoneInfo(settings.app_timezone)).time()
    start, end = restaurant.open_hours.split("-", 1)
    start_t, end_t = time.fromisoformat(start), time.fromisoformat(end)
    return start_t <= local < end_t if start_t <= end_t else local >= start_t or local < end_t


def get_cart(session, user, now, lock=False):
    q = (
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
    )
    if lock:
        q = q.with_for_update().execution_options(populate_existing=True)
    cart = session.scalar(q)
    if cart is None:
        cart = Cart(id=str(uuid4()), user_id=user.id, restaurant_id=None, updated_at=now)
        session.add(cart)
        session.flush()
    return cart


def empty_cart(cart, now):
    cart.items.clear()
    cart.restaurant_id = None
    cart.updated_at = now


def set_cart_quantity(session, user, dish_id, quantity, now):
    cart = get_cart(session, user, now, lock=True)
    item = next((i for i in cart.items if i.dish_id == dish_id), None)
    if item is None:
        raise HTTPException(404, "ITEM_NOT_IN_CART")
    if quantity == 0:
        cart.items.remove(item)
        if not cart.items:
            cart.restaurant_id = None
    else:
        check_dish_safety(item.dish, user)
        item.quantity = quantity
    cart.updated_at = now
    session.flush()
    return cart_payload(cart)


def check_can_order(restaurant, user, now):
    if restaurant.city.casefold() != user.city.casefold():
        raise HTTPException(409, "CITY_MISMATCH")
    if not is_open_now(restaurant, now):
        raise HTTPException(409, "RESTAURANT_CLOSED")


def check_dish_safety(dish, user):
    diet = (user.diet or "").strip().casefold()
    veg_type = (dish.veg_type or "").strip().casefold()
    if diet == "jain" and (veg_type != "veg" or not dish.jain_friendly):
        raise HTTPException(422, "DIET_RESTRICTION")
    if diet == "veg" and veg_type != "veg":
        raise HTTPException(422, "DIET_RESTRICTION")
    if diet == "eggetarian" and veg_type not in ("veg", "egg"):
        raise HTTPException(422, "DIET_RESTRICTION")
    if veg_type not in ("veg", "egg", "nonveg"):
        raise HTTPException(422, "DIET_RESTRICTION")
    dish_allergens = {str(value).strip().casefold() for value in dish.allergens or []}
    user_allergens = {str(value).strip().casefold() for value in user.allergens or []}
    unsafe = dish_allergens & user_allergens
    if unsafe:
        raise HTTPException(422, {"code": "ALLERGEN_CONFLICT", "allergens": sorted(unsafe)})


def cart_items_checked(cart, user):
    for item in cart.items:
        check_dish_safety(item.dish, user)


def cart_fingerprint(cart):
    snapshot = {
        "restaurant_id": cart.restaurant_id,
        "items": sorted(
            [
                {
                    "dish_id": item.dish_id,
                    "quantity": item.quantity,
                    "unit_price": item.dish.price,
                }
                for item in cart.items
            ],
            key=lambda row: row["dish_id"],
        ),
    }
    encoded = json.dumps(snapshot, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def cart_payload(cart):
    items = [
        {
            "dish_id": i.dish_id,
            "name": i.dish.name,
            "quantity": i.quantity,
            "unit_price": i.dish.price,
            "line_total": i.quantity * i.dish.price,
        }
        for i in cart.items
    ]
    return {
        "id": cart.id,
        "restaurant_id": cart.restaurant_id,
        "items": items,
        "total": sum(i["line_total"] for i in items),
    }


def add_cart_item(session, user, dish_id, quantity, now):
    dish = session.get(Dish, dish_id)
    if dish is None:
        raise HTTPException(404, "DISH_NOT_FOUND")
    check_dish_safety(dish, user)
    restaurant = session.get(Restaurant, dish.restaurant_id)
    check_can_order(restaurant, user, now)
    cart = get_cart(session, user, now, lock=True)
    if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
        raise HTTPException(409, "MIXED_RESTAURANTS")
    cart.restaurant_id = dish.restaurant_id
    existing = next((i for i in cart.items if i.dish_id == dish_id), None)
    if existing:
        existing.quantity += quantity
    else:
        cart.items.append(CartItem(id=str(uuid4()), dish_id=dish_id, quantity=quantity))
    cart.updated_at = now
    session.flush()
    return cart_payload(cart)


SPICY_LEVEL = 3
FILLER_WORDS = {
    "a",
    "an",
    "any",
    "dish",
    "eat",
    "food",
    "hot",
    "i",
    "me",
    "some",
    "something",
    "spicy",
    "tasty",
    "to",
    "veg",
    "vegetarian",
    "want",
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
    "lunch",
    "dinner",
    "breakfast",
    "meal",
    "light",
    "jain",
    "eggetarian",
    "nonveg",
    "non",
    "get",
    "order",
    "please",
    "for",
    "office",
}


def singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and word[-2] != "s" else word


def search_restaurants(
    session, user, city, cuisine, diet, max_price, min_rating, max_eta, query, min_spice_level, now
):
    # City and diet always come from the saved profile. The arguments are accepted so that
    # existing clients keep working.
    statement = select(Restaurant).where(Restaurant.city.ilike(user.city))
    query_words = re.findall(r"[a-z0-9]+", (query or "").casefold())
    words = [singular(word) for word in query_words if word not in FILLER_WORDS]
    name_query = " ".join(words)
    if "spicy" in query_words:
        min_spice_level = max(min_spice_level or 0, SPICY_LEVEL)
    if cuisine:
        statement = statement.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        statement = statement.where(Restaurant.rating >= min_rating)
    result = []
    selected_diet = user.diet
    restaurants = session.scalars(statement.options(selectinload(Restaurant.dishes))).all()
    if words:
        # Prefer dishes that match. Only if no dish does, fall back to restaurant or cuisine.
        matches = {
            r.id: [d for d in r.dishes if all(word in d.name.casefold() for word in words)]
            for r in restaurants
        }
        if not any(matches.values()):
            matches = {
                r.id: r.dishes
                for r in restaurants
                if name_query in f"{r.name} {r.cuisine}".casefold()
            }
    else:
        matches = {r.id: r.dishes for r in restaurants}
    for restaurant in restaurants:
        dishes = matches.get(restaurant.id, [])
        dishes = [d for d in dishes if not (set(d.allergens or []) & set(user.allergens or []))]
        if selected_diet == "jain":
            dishes = [d for d in dishes if d.veg_type == "veg" and d.jain_friendly]
        elif selected_diet == "veg":
            dishes = [d for d in dishes if d.veg_type == "veg"]
        elif selected_diet == "eggetarian":
            dishes = [d for d in dishes if d.veg_type in ("veg", "egg")]
        elif selected_diet == "nonveg":
            dishes = [d for d in dishes if d.veg_type in ("veg", "egg", "nonveg")]
        if max_price is not None:
            dishes = [d for d in dishes if d.price <= max_price]
        if min_spice_level is not None:
            dishes = [d for d in dishes if d.spice_level >= min_spice_level]
        passing = [(d, eta_minutes(restaurant, user, d.prep_minutes)) for d in dishes]
        if max_eta is not None:
            passing = [(d, eta) for d, eta in passing if eta <= max_eta]
        if not passing:
            continue
        passing.sort(key=lambda item: (item[1], -item[0].rating))
        matching_dishes = [
            {
                "id": dish.id,
                "name": dish.name,
                "price": dish.price,
                "spice_level": dish.spice_level,
            }
            for dish, _ in passing[:3]
        ]
        result.append(
            {
                "id": restaurant.id,
                "name": restaurant.name,
                "city": restaurant.city,
                "cuisine": restaurant.cuisine,
                "rating": restaurant.rating,
                "price_band": restaurant.price_band,
                "is_open": is_open_now(restaurant, now),
                "eta_minutes": passing[0][1],
                "matching_dishes": matching_dishes,
            }
        )
    return result


def order_status(order, now):
    if order.cancelled_at is not None:
        return "CANCELLED"
    elapsed = (now - order.placed_at).total_seconds()
    return next((name for name, seconds in reversed(STAGES) if elapsed >= seconds), "PLACED")


def order_payload(order, now):
    return {
        "id": order.id,
        "restaurant_id": order.restaurant_id,
        "total": order.total,
        "delivery_address": order.delivery_address,
        "placed_at": order.placed_at.isoformat(),
        "status": order_status(order, now),
        "items": [
            {
                "dish_id": i.dish_id,
                "name": i.dish_name,
                "quantity": i.quantity,
                "unit_price": i.unit_price,
            }
            for i in order.items
        ],
    }


def preview_order(session, user, now, approve_budget=False, approve_high_value=False):
    cart = get_cart(session, user, now, lock=True)
    if not cart.items or not cart.restaurant_id:
        raise HTTPException(400, "CART_EMPTY")
    restaurant = session.get(Restaurant, cart.restaurant_id)
    check_can_order(restaurant, user, now)
    cart_items_checked(cart, user)
    total = sum(i.quantity * i.dish.price for i in cart.items)
    need_budget = total > user.budget
    need_high = total > 2000
    if need_high and not approve_high_value:
        raise HTTPException(409, {"code": "HIGH_VALUE_CONFIRMATION_REQUIRED", "total": total})
    if need_budget and not approve_budget:
        raise HTTPException(
            409, {"code": "BUDGET_APPROVAL_REQUIRED", "budget": user.budget, "total": total}
        )
    session.execute(
        update(OrderConfirmation)
        .where(OrderConfirmation.user_id == user.id, OrderConfirmation.consumed.is_(False))
        .values(consumed=True)
    )
    confirmation = OrderConfirmation(
        id=str(uuid4()),
        user_id=user.id,
        cart_total=total,
        cart_hash=cart_fingerprint(cart),
        requires_budget_approval=need_budget,
        requires_high_value_approval=need_high,
        budget_approved=approve_budget,
        high_value_approved=approve_high_value,
        consumed=False,
        created_at=now,
    )
    session.add(confirmation)
    session.flush()
    return {
        "confirmation_id": confirmation.id,
        "total": total,
        "budget": user.budget,
        "budget_approval_required": need_budget,
        "high_value_approval_required": need_high,
    }


def place_order(session, user, now, confirmation_id):
    cart = get_cart(session, user, now, lock=True)
    if not cart.items or not cart.restaurant_id:
        raise HTTPException(400, "CART_EMPTY")
    restaurant = session.get(Restaurant, cart.restaurant_id)
    check_can_order(restaurant, user, now)
    cart_items_checked(cart, user)
    total = sum(i.quantity * i.dish.price for i in cart.items)
    confirmation = session.scalar(
        select(OrderConfirmation)
        .where(OrderConfirmation.id == confirmation_id, OrderConfirmation.user_id == user.id)
        .with_for_update()
    )
    if confirmation is None:
        raise HTTPException(409, "INVALID_CONFIRMATION")
    if confirmation.consumed:
        raise HTTPException(409, "CONFIRMATION_ALREADY_USED")
    if now >= confirmation.created_at + CONFIRMATION_TTL:
        raise HTTPException(409, "CONFIRMATION_EXPIRED")
    if confirmation.cart_total != total or confirmation.cart_hash != cart_fingerprint(cart):
        raise HTTPException(409, "CART_CHANGED")
    if total > user.budget and not confirmation.budget_approved:
        raise HTTPException(409, "BUDGET_APPROVAL_REQUIRED")
    if total > 2000 and not confirmation.high_value_approved:
        raise HTTPException(409, "HIGH_VALUE_CONFIRMATION_REQUIRED")
    confirmation.consumed = True
    order = Order(
        id=str(uuid4()),
        user_id=user.id,
        restaurant_id=restaurant.id,
        total=total,
        delivery_address=user.address or f"{user.city} city center",
        placed_at=now,
    )
    for item in cart.items:
        order.items.append(
            OrderItem(
                id=str(uuid4()),
                dish_id=item.dish_id,
                dish_name=item.dish.name,
                quantity=item.quantity,
                unit_price=item.dish.price,
            )
        )
    session.add(order)
    empty_cart(cart, now)
    session.flush()
    return order_payload(order, now)


def owned_order(session, user, order_id):
    order = session.scalar(
        select(Order)
        .where(Order.id == order_id, Order.user_id == user.id)
        .options(selectinload(Order.items))
    )
    if order is None:
        raise HTTPException(404, "ORDER_NOT_FOUND")
    return order


def get_menu(session, user, restaurant_id):
    restaurant = session.scalar(
        select(Restaurant)
        .where(Restaurant.id == restaurant_id)
        .options(selectinload(Restaurant.dishes))
    )
    if restaurant is None:
        raise HTTPException(404, "RESTAURANT_NOT_FOUND")
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "cuisine": restaurant.cuisine,
        "rating": restaurant.rating,
        "is_open": restaurant.is_open,
        "menu": [
            {
                "id": dish.id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": dish.jain_friendly,
                "spice_level": dish.spice_level,
                "allergens": dish.allergens,
                "price": dish.price,
                "prep_minutes": dish.prep_minutes,
                "rating": dish.rating,
            }
            for dish in restaurant.dishes
        ],
    }


def cancel_order(session, user, order_id, now):
    order = owned_order(session, user, order_id)
    status = order_status(order, now)
    if status not in ("PLACED", "ACCEPTED"):
        raise HTTPException(409, {"code": "ORDER_NOT_CANCELLABLE", "message": status})
    order.cancelled_at = now
    session.flush()
    return order_payload(order, now)
