# Twiggy Genie

Twiggy Genie is a food-ordering API with an MCP server and a web agent planned around shared commerce services.

## Setup

Use Python 3.12 and PostgreSQL. Copy `.env.example` to `.env`, then install:

```sh
pip install -e ".[dev]"
alembic upgrade head
python -m app.db.seed
uvicorn app.main:app --reload
```

Health check: `GET /api/health`.

The seed script updates dataset rows by their original IDs, so running it again does not create duplicates.

## Phase 2 HTTP API

All profile and commerce routes require `Authorization: Bearer <token>`, except signup, login, and eval token.

- `POST /api/auth/signup`: email, password, city, diet, allergens, budget; returns bearer token and profile.
- `POST /api/auth/login`: email/password; returns a fresh bearer token and profile.
- `GET/PATCH /api/auth/profile`: view or update authenticated city, diet, allergens, budget and delivery address/coordinates.
- `POST /api/eval/token`: diet, allergens, city, budget; creates a fresh eval profile and returns `{"token":"..."}`.
- `GET /api/restaurants`: optional city, cuisine, diet, max_price, min_rating, max_eta_minutes, query filters.
- `GET /api/restaurants/{id}`: restaurant and full menu.
- `GET /api/cart`, `POST /api/cart/items`, `PATCH/DELETE /api/cart/items/{dish_id}`, `DELETE /api/cart`.
- `POST /api/orders`: place from current cart; `GET /api/orders` list; `GET /api/orders/{id}` track; `POST /api/orders/{id}/cancel` cancel.

ETA uses dish prep plus Haversine distance, a 1.3 road multiplier and 20 km/h speed. Profile coordinates override city center. Search ETA uses the longest preparation time among matching dishes.

Simulator status derives from persisted UTC `placed_at`: PLACED immediately, ACCEPTED after 1 minute, PREPARING after 3 minutes, OUT_FOR_DELIVERY after 15 minutes, DELIVERED after 30 minutes. No in-memory worker is required, so progression survives process restart. Orders can be cancelled while PLACED or ACCEPTED.

## Phase 4 Genie agent API

Configure one OpenAI-compatible chat-completions provider in `.env`:

- `LLM_BASE_URL`: provider API base URL (the client appends `/chat/completions`).
- `LLM_API_KEY`: provider key.
- `LLM_MODEL`: model identifier.
- `MCP_BASE_URL`: this app's authenticated MCP endpoint, default `http://localhost:8000/mcp`.
- `LLM_TIMEOUT_SECONDS`, `AGENT_MAX_TOOL_CALLS`, `AGENT_MAX_HISTORY_MESSAGES`: request timeout and loop/history bounds.

`POST /api/chat` requires a bearer token and accepts `{"message":"...", "conversation_id":"optional UUID"}`. The response is Server-Sent Events with `text`, `tool_call`, `tool_result`, `preview`, `cart`, `error`, `done`, and `end` event names. Conversation history is stored per authenticated user in PostgreSQL; IDs belonging to another user return 404.

The agent uses the official MCP SDK client against this app's `/mcp` endpoint and passes the caller's bearer token. Commerce operations stay behind MCP tools. The existing eight tools remain unchanged; `update_cart_item` is an additional tool for setting quantities or removing a cart item with quantity zero.

Order placement is guarded in code: the latest user message must approve a preview already shown, and the submitted confirmation ID must match that preview. Budget and high-value approval flags are not trusted from model arguments. Any spending cap stated in conversation is retained and checked against the cart preview and order confirmation. Tool calls are bounded, and provider timeouts and rate limits return SSE error events.
