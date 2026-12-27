import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.loop import run_turn
from app.api.health import get_db
from app.db.models import Conversation, User
from app.db.session import SessionLocal
from app.security import current_user

router = APIRouter(prefix="/chat", tags=["chat"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1000)


@router.post("")
def chat(
    body: ChatRequest,
    request: Request,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
):
    token = request.headers["Authorization"].split(" ", 1)[1].strip()
    user_id = user.id
    # Give the connection back now. It would otherwise stay open while the model is thinking.
    session.close()

    async def stream():
        with SessionLocal() as session:
            row = session.get(Conversation, user_id)
            state = json.loads(json.dumps(row.state)) if row else {}
        try:
            async for item in run_turn(token, state, body.message):
                yield f"data: {json.dumps(item)}\n\n"
        finally:
            with SessionLocal.begin() as session:
                session.merge(Conversation(user_id=user_id, state=state))

    return StreamingResponse(
        stream(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )
