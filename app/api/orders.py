import asyncio
import json
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.health import get_db
from app.clock import current_time
from app.db.models import Order, User
from app.db.session import SessionLocal
from app.schemas import PlaceOrderRequest, PreviewOrderRequest
from app.security import current_user
from app.services.commerce import cancel_order as cancel_order_service
from app.services.commerce import (
    order_payload,
    order_status,
    owned_order,
    place_order,
    preview_order,
)

router = APIRouter(prefix="/orders", tags=["orders"])
STATUS_CHECK_SECONDS = 5


@router.post("/preview")
def preview(
    body: PreviewOrderRequest,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    result = preview_order(session, user, now, body.approve_budget, body.approve_high_value)
    session.commit()
    return result


@router.post("")
def checkout(
    body: PlaceOrderRequest | None = None,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    if body is None or body.confirmation_id is None:
        raise HTTPException(400, "MISSING_CONFIRMATION_ID")
    result = place_order(session, user, now, body.confirmation_id)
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
    return [order_payload(o, now) for o in orders]


@router.get("/{order_id}")
def track_order(
    order_id: str,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    return order_payload(owned_order(session, user, order_id), now)


def latest_status(order_id: str) -> str:
    with SessionLocal() as session:
        return order_status(session.get(Order, order_id), current_time())


@router.get("/{order_id}/events")
def order_events(
    order_id: str, user: User = Depends(current_user), session: Session = Depends(get_db)
):
    """Push the status each time it changes, until the order is delivered or cancelled."""
    owned_order(session, user, order_id)
    session.close()  # The stream can last 30 minutes, so do not hold a connection.

    async def stream():
        last = None
        while last not in ("DELIVERED", "CANCELLED"):
            status = await run_in_threadpool(latest_status, order_id)
            if status != last:
                yield f"data: {json.dumps({'order_id': order_id, 'status': status})}\n\n"
            else:
                yield ": still here\n\n"
            last = status
            await asyncio.sleep(STATUS_CHECK_SECONDS)

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


@router.post("/{order_id}/cancel")
def cancel_order(
    order_id: str,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    result = cancel_order_service(session, user, order_id, now)
    session.commit()
    return result
