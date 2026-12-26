from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.health import get_db
from app.clock import current_time
from app.db.models import Restaurant, User
from app.schemas import SearchFilters
from app.security import current_user
from app.services.commerce import search_restaurants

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
        now,
    )


@router.get("/{restaurant_id}")
def restaurant_menu(
    restaurant_id: str, user: User = Depends(current_user), session: Session = Depends(get_db)
):
    restaurant = session.scalar(
        select(Restaurant)
        .where(Restaurant.id == restaurant_id)
        .options(selectinload(Restaurant.dishes))
    )
    if restaurant is None:
        raise HTTPException(404, "Restaurant not found")
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "cuisine": restaurant.cuisine,
        "rating": restaurant.rating,
        "is_open": restaurant.is_open,
        "menu": [
            {
                "id": d.id,
                "name": d.name,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": d.allergens,
                "price": d.price,
                "prep_minutes": d.prep_minutes,
                "rating": d.rating,
            }
            for d in restaurant.dishes
        ],
    }
