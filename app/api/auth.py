from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.health import get_db
from app.clock import current_time
from app.db.models import User
from app.schemas import LoginRequest, ProfileUpdate, SignupRequest
from app.security import current_user, hash_password, issue_token, new_user_id, verify_password
from app.services.commerce import empty_cart, get_cart

router = APIRouter(prefix="/auth", tags=["auth"])


def profile_payload(user):
    return {
        "id": user.id,
        "email": user.email,
        "diet": user.diet,
        "allergens": user.allergens,
        "city": user.city,
        "budget": user.budget,
        "address": user.address,
        "address_lat": user.address_lat,
        "address_lng": user.address_lng,
    }


@router.post("/signup", status_code=201)
def signup(body: SignupRequest, session: Session = Depends(get_db)):
    email = body.email.lower()
    if session.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Email already registered")
    user = User(
        id=new_user_id(),
        email=email,
        password_hash=hash_password(body.password),
        diet=body.diet,
        allergens=body.allergens,
        city=body.city,
        budget=body.budget,
        created_at=datetime.now(UTC),
    )
    session.add(user)
    session.flush()
    token = issue_token(session, user)
    session.commit()
    return {"token": token, "token_type": "bearer", "profile": profile_payload(user)}


@router.post("/login")
def login(body: LoginRequest, session: Session = Depends(get_db)):
    user = session.scalar(select(User).where(User.email == body.email.lower()))
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    token = issue_token(session, user)
    session.commit()
    return {"token": token, "token_type": "bearer", "profile": profile_payload(user)}


@router.get("/profile")
def get_profile(user: User = Depends(current_user)):
    return profile_payload(user)


@router.patch("/profile")
def update_profile(
    body: ProfileUpdate,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
    now: datetime = Depends(current_time),
):
    if body.city and body.city.casefold() != user.city.casefold():
        empty_cart(get_cart(session, user, now, lock=True), now)
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(user, key, value)
    session.commit()
    session.refresh(user)
    return profile_payload(user)
