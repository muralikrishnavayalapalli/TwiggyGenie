from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.health import get_db
from app.clock import current_time
from app.db.models import User
from app.schemas import CartItemRequest, QuantityUpdate
from app.security import current_user
from app.services.commerce import (
    add_cart_item,
    cart_payload,
    empty_cart,
    get_cart,
    set_cart_quantity,
)

router = APIRouter(prefix="/cart", tags=["cart"])


@router.get("")
def view_cart(
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    return cart_payload(get_cart(session, user, now))


@router.post("/items")
def add_item(
    body: CartItemRequest,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    result = add_cart_item(session, user, body.dish_id, body.quantity, now)
    session.commit()
    return result


@router.patch("/items/{dish_id}")
def update_item(
    dish_id: str,
    body: QuantityUpdate,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    result = set_cart_quantity(session, user, dish_id, body.quantity, now)
    session.commit()
    return result


@router.delete("/items/{dish_id}")
def remove_item(
    dish_id: str,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    result = set_cart_quantity(session, user, dish_id, 0, now)
    session.commit()
    return result


@router.delete("")
def clear_cart(
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    cart = get_cart(session, user, now, lock=True)
    empty_cart(cart, now)
    session.commit()
    return cart_payload(cart)
