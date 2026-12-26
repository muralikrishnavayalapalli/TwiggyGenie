"""Authenticated streaming chat API for the Genie agent."""

import json
from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.agent.loop import run_agent
from app.api.health import get_db
from app.db.models import AgentConversation, User
from app.db.session import SessionLocal
from app.security import current_user

router = APIRouter(tags=["agent"])


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = Field(default=None, min_length=36, max_length=36)


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/chat")
def chat(
    body: ChatRequest,
    request: Request,
    user: User = Depends(current_user),
    session: Session = Depends(get_db),
):
    now = datetime.now(UTC)
    if body.conversation_id:
        conversation = session.get(AgentConversation, body.conversation_id)
        if conversation is None or conversation.user_id != user.id:
            raise HTTPException(404, "CONVERSATION_NOT_FOUND")
    else:
        conversation = AgentConversation(
            id=str(uuid4()),
            user_id=user.id,
            created_at=now,
            updated_at=now,
            messages=[],
        )
        session.add(conversation)
        session.flush()

    authorization = request.headers.get("Authorization", "")
    scheme, separator, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not separator or not token.strip():
        raise HTTPException(401, "Bearer token required")

    conversation_id = conversation.id
    history = list(conversation.messages or [])
    history.append({"role": "user", "content": body.message})
    conversation.messages = history
    conversation.updated_at = now
    session.commit()

    async def stream():
        yield _sse("cart", {"conversation_id": conversation_id})
        async for item in run_agent(body.message, history[:-1], token.strip()):
            event = item.get("event", "text")
            data = item.get("data", {})
            if event == "done":
                saved = data.get("conversation", history)
                with SessionLocal() as db:
                    record = db.get(AgentConversation, conversation_id)
                    if record is not None and record.user_id == user.id:
                        record.messages = saved
                        record.updated_at = datetime.now(UTC)
                        db.commit()
            yield _sse(event, data)
        yield _sse("end", {"conversation_id": conversation_id})

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
