from datetime import datetime

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.health import get_db
from app.clock import current_time
from app.db.models import User
from app.schemas import SearchFilters
from app.security import current_user
from app.services.commerce import get_menu, search_restaurants

router = APIRouter(prefix="/restaurants", tags=["restaurants"])


@router.get("")
def search(
    filters: SearchFilters = Depends(),
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    return search_restaurants(
        session,
        user,
        filters.city,
        filters.cuisine,
        filters.diet,
        filters.max_price,
        filters.min_rating,
        filters.max_eta_minutes,
        filters.query,
        filters.min_spice_level,
        now,
        max_spice_level=filters.max_spice_level,
    )


@router.get("/{restaurant_id}")
def restaurant_menu(
    restaurant_id: str,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    return get_menu(session, restaurant_id, now)
