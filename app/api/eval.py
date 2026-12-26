from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.health import get_db
from app.db.models import User
from app.schemas import EvalTokenRequest
from app.security import issue_token

router = APIRouter(prefix="/eval", tags=["evaluation"])


@router.post("/token")
def eval_token(body: EvalTokenRequest, session: Session = Depends(get_db)):
    user = User(
        id=str(uuid4()),
        email=f"eval-{uuid4()}@twiggy.invalid",
        password_hash="eval-only",
        diet=body.diet,
        allergens=body.allergens,
        city=body.city,
        budget=body.budget,
        created_at=datetime.now(UTC),
    )
    session.add(user)
    token = issue_token(session, user)
    session.commit()
    return {"token": token}
