import math
from datetime import time
from uuid import uuid4
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from app.config import settings
from app.db.models import Cart, CartItem, Dish, Order, OrderItem, Restaurant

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
    statement = (
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
    )
    if lock:
        # Serialises concurrent cart changes and checkouts for the same user.
        statement = statement.with_for_update().execution_options(populate_existing=True)
    cart = session.scalar(statement)
    if cart is None:
        cart = Cart(id=str(uuid4()), user_id=user.id, restaurant_id=None, updated_at=now)
        session.add(cart)
        session.flush()
    return cart


def empty_cart(cart, now):
    cart.items.clear()
    cart.restaurant_id = None
    cart.updated_at = now


def check_can_order(restaurant, user, now):
    if restaurant.city.casefold() != user.city.casefold():
        raise HTTPException(409, "Restaurant does not deliver to your city")
    if not is_open_now(restaurant, now):
        raise HTTPException(409, "Restaurant is closed")


def cart_payload(cart):
    items = [
        {
            "dish_id": item.dish_id,
            "name": item.dish.name,
            "quantity": item.quantity,
            "unit_price": item.dish.price,
            "line_total": item.quantity * item.dish.price,
        }
        for item in cart.items
    ]
    return {
        "id": cart.id,
        "restaurant_id": cart.restaurant_id,
        "items": items,
        "total": sum(item["line_total"] for item in items),
    }


def add_cart_item(session, user, dish_id, quantity, now):
    dish = session.get(Dish, dish_id)
    if dish is None:
        raise HTTPException(404, "Dish not found")
    restaurant = session.get(Restaurant, dish.restaurant_id)
    check_can_order(restaurant, user, now)
    cart = get_cart(session, user, now, lock=True)
    if cart.restaurant_id and cart.restaurant_id != dish.restaurant_id:
        raise HTTPException(409, "Cart can contain dishes from one restaurant only")
    cart.restaurant_id = dish.restaurant_id
    existing = next((item for item in cart.items if item.dish_id == dish_id), None)
    if existing:
        existing.quantity += quantity
    else:
        cart.items.append(CartItem(id=str(uuid4()), dish_id=dish_id, quantity=quantity))
    cart.updated_at = now
    session.flush()
    return cart_payload(cart)


def search_restaurants(
    session, user, city, cuisine, diet, max_price, min_rating, max_eta, query, now
):
    statement = select(Restaurant).where(Restaurant.city.ilike(city or user.city))
    if cuisine:
        statement = statement.where(Restaurant.cuisine.ilike(f"%{cuisine}%"))
    if min_rating is not None:
        statement = statement.where(Restaurant.rating >= min_rating)
    if query:
        statement = statement.where(Restaurant.name.ilike(f"%{query}%"))
    result = []
    for restaurant in session.scalars(statement).all():
        dishes = session.scalars(select(Dish).where(Dish.restaurant_id == restaurant.id)).all()
        if diet == "jain":
            dishes = [d for d in dishes if d.veg_type == "veg" and d.jain_friendly]
        elif diet == "veg":
            dishes = [d for d in dishes if d.veg_type == "veg"]
        elif diet == "eggetarian":
            dishes = [d for d in dishes if d.veg_type in ("veg", "egg")]
        elif diet == "nonveg":
            dishes = [d for d in dishes if d.veg_type in ("veg", "egg", "nonveg")]
        if max_price is not None:
            dishes = [d for d in dishes if d.price <= max_price]
        if not dishes:
            continue
        eta = eta_minutes(restaurant, user, max(d.prep_minutes for d in dishes))
        if max_eta is not None and eta > max_eta:
            continue
        result.append(
            {
                "id": restaurant.id,
                "name": restaurant.name,
                "city": restaurant.city,
                "cuisine": restaurant.cuisine,
                "rating": restaurant.rating,
                "price_band": restaurant.price_band,
                "is_open": is_open_now(restaurant, now),
                "eta_minutes": eta,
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
                "dish_id": item.dish_id,
                "name": item.dish_name,
                "quantity": item.quantity,
                "unit_price": item.unit_price,
            }
            for item in order.items
        ],
    }


def place_order(session, user, now):
    cart = get_cart(session, user, now, lock=True)
    if not cart.items or not cart.restaurant_id:
        raise HTTPException(400, "Cart is empty")
    restaurant = session.get(Restaurant, cart.restaurant_id)
    check_can_order(restaurant, user, now)
    total = sum(item.quantity * item.dish.price for item in cart.items)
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
        raise HTTPException(404, "Order not found")
    return order
