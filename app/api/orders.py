from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.health import get_db
from app.clock import current_time
from app.db.models import Order, User
from app.security import current_user
from app.services.commerce import order_payload, order_status, owned_order, place_order

router = APIRouter(prefix="/orders", tags=["orders"])


@router.post("")
def checkout(
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    result = place_order(session, user, now)
    session.commit()
    return result


@router.get("")
def list_orders(
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    orders = session.scalars(
        select(Order)
        .where(Order.user_id == user.id)
        .options(selectinload(Order.items))
        .order_by(Order.placed_at.desc())
    ).all()
    return [order_payload(order, now) for order in orders]


@router.get("/{order_id}")
def track_order(
    order_id: str,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    return order_payload(owned_order(session, user, order_id), now)


@router.post("/{order_id}/cancel")
def cancel_order(
    order_id: str,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    order = owned_order(session, user, order_id)
    status = order_status(order, now)
    if status not in ("PLACED", "ACCEPTED"):
        raise HTTPException(409, f"Order cannot be cancelled at status {status}")
    order.cancelled_at = now
    session.commit()
    return order_payload(order, now)
