"""Agent-facing cart mutation service."""

from fastapi import HTTPException

from app.db.models import CartItem
from app.services.commerce import cart_payload, get_cart


def update_cart_item(session, user, dish_id, quantity, now):
    cart = get_cart(session, user, now, lock=True)
    item = next((entry for entry in cart.items if entry.dish_id == dish_id), None)
    if item is None:
        raise HTTPException(404, "CART_ITEM_NOT_FOUND")
    if quantity == 0:
        cart.items.remove(item)
        session.delete(item)
    else:
        item.quantity = quantity
    if not cart.items:
        cart.restaurant_id = None
    cart.updated_at = now
    session.flush()
    return cart_payload(cart)
