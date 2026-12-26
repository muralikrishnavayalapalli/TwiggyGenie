import json
from uuid import uuid4

from fastapi.testclient import TestClient

from app.db.models import AgentConversation
from app.db.session import SessionLocal
from app.main import app

client = TestClient(app)


def signup():
    response = client.post(
        "/api/auth/signup",
        json={
            "email": f"{uuid4()}@example.com",
            "password": "securepass123",
            "city": "Bengaluru",
            "diet": "veg",
            "allergens": [],
            "budget": 500,
        },
    )
    assert response.status_code == 201
    return response.json()["token"]


def test_chat_sse_persists_history_and_rejects_other_users_conversation(monkeypatch):
    async def fake_run_agent(message, history, token):
        saved = [\n            *history,\n            {"role": "user", "content": message},\n            {"role": "assistant", "content": "Hello from Genie"},\n        ]
        yield {"event": "text", "data": {"text": "Hello from Genie"}}
        yield {"event": "done", "data": {"conversation": saved}}

    monkeypatch.setattr("app.api.agent.run_agent", fake_run_agent)
    token = signup()
    response = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {token}"},
        json={"message": "Hello"},
    )

    assert response.status_code == 200
    assert "event: text" in response.text
    assert "event: done" in response.text
    conversation_id = json.loads(
        next(line[6:] for line in response.text.splitlines() if line.startswith("data: "))
    )["conversation_id"]

    with SessionLocal() as session:
        conversation = session.get(AgentConversation, conversation_id)
        assert conversation.messages[-1]["content"] == "Hello from Genie"

    other_token = signup()
    denied = client.post(
        "/api/chat",
        headers={"Authorization": f"Bearer {other_token}"},
        json={"message": "continue", "conversation_id": conversation_id},
    )
    assert denied.status_code == 404
