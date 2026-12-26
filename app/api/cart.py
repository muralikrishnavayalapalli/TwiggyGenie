from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from app.api.health import get_db
from app.db.models import User
from app.schemas import CartItemRequest, QuantityUpdate
from app.security import current_user
from app.services.commerce import cart_payload, get_cart, add_cart_item, now_utc

router = APIRouter(prefix="/cart", tags=["cart"])

@router.get("")
def view_cart(user: User = Depends(current_user), session: Session = Depends(get_db)):
    return cart_payload(get_cart(session, user))

@router.post("/items")
def add_item(body: CartItemRequest, user: User = Depends(current_user),
             session: Session = Depends(get_db)):
    result = add_cart_item(session, user, body.dish_id, body.quantity)
    session.commit()
    return result

@router.patch("/items/{dish_id}")
def update_item(dish_id: str, body: QuantityUpdate, user: User = Depends(current_user),
                session: Session = Depends(get_db)):
    cart = get_cart(session, user)
    item = next((entry for entry in cart.items if entry.dish_id == dish_id), None)
    if item is None:
        raise HTTPException(404, "Cart item not found")
    item.quantity = body.quantity
    cart.updated_at = now_utc()
    session.commit()
    return cart_payload(cart)

@router.delete("/items/{dish_id}")
def remove_item(dish_id: str, user: User = Depends(current_user),
                session: Session = Depends(get_db)):
    cart = get_cart(session, user)
    item = next((entry for entry in cart.items if entry.dish_id == dish_id), None)
    if item is None:
        raise HTTPException(404, "Cart item not found")
    cart.items.remove(item)
    if not cart.items:
        cart.restaurant_id = None
    cart.updated_at = now_utc()
    session.commit()
    return cart_payload(cart)

@router.delete("")
def clear_cart(user: User = Depends(current_user), session: Session = Depends(get_db)):
    cart = get_cart(session, user)
    cart.items.clear()
    cart.restaurant_id = None
    cart.updated_at = now_utc()
    session.commit()
    return cart_payload(cart)
