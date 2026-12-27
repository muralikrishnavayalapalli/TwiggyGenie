# Architecture

```mermaid
flowchart LR
    Web[Web page] -->|POST /api/chat, SSE| Agent[Genie agent loop]
    Agent -->|chat completions| LLM[LLM provider]
    Agent -->|MCP with the user's token| MCP["/mcp"]
    Client[Other MCP clients] -->|bearer token| MCP
    Web -->|REST| API[REST routes]
    MCP --> Service[Commerce service]
    API --> Service
    Service --> DB[(PostgreSQL)]
```

It is one FastAPI process. The REST routes and MCP tools are thin and call the same functions in
`app/services/commerce.py`, so a rule is written once and applies everywhere. Genie calls our own
`/mcp` endpoint with the user's token, so it has no more access than any other client.

| Path | Contents |
|---|---|
| `app/services/commerce.py` | Search, ETA, cart, safety checks, preview, orders, status |
| `app/mcp.py` | MCP tools with typed input and output |
| `app/agent/loop.py` | Agent loop, approvals, SSE events |
| `app/agent/rules.py` | Reads "yes", budgets, allergens and diet from the message |
| `app/agent/llm.py` | LLM calls, one retry and the fallback model |
| `app/api/` | Auth, profile, cart, orders, chat and eval token routes |
| `app/web/index.html` | Web page, plain HTML and JavaScript |
| `evals/run.py` | Evaluation script |

## Data model

| Table | Holds | Linked to |
|---|---|---|
| `restaurants` | City, cuisine, location, opening hours, rating | |
| `dishes` | Price, diet type, allergens, spice, prep time | restaurant |
| `users` | Email, password hash, city, diet, allergens, budget, address | |
| `auth_tokens` | Token hash and expiry | user |
| `carts`, `cart_items` | One cart per user and its dishes | user, dish |
| `order_confirmations` | Cart hash, total, approvals, used flag | user |
| `orders`, `order_items` | Total, time and the price paid per dish | user, restaurant |
| `conversations` | Recent chat turns and the waiting preview | user |

## Data and access

- Passwords use salted PBKDF2. Bearer tokens are random, stored only as SHA-256 hashes, and expire.
- Every cart, order, confirmation and conversation has a `user_id`. Queries filter on the user from
  the token. No tool takes a user id, and another user's order looks like a missing one.
- MCP runs in stateless mode. Each request is authenticated on its own, so a session cannot carry
  one user's identity into another user's request.

## Why the confirmation id lives in code

A model can be wrong or can be tricked by text, so "the user agreed" cannot be something it only
claims. `preview_order` checks the cart and saves a row with a random id, the user, the total and a
hash of the cart. `place_order` locks that row and rejects it when it:

- belongs to another user or does not exist,
- was already used or is 5 minutes old,
- does not match the current dishes, quantities or prices,
- lacks an approval that the total needs.

Opening hours, city, diet and allergens are checked again at the same time. The id is marked as
used in the same transaction that creates the order, and the cart row is locked, so two requests at
once create one order.

Above Rs 2,000 or the saved budget, the first preview of a cart is refused and the refusal is
saved. Approval flags are accepted only when that refusal exists for the same cart.

## Ask versus act

| Situation | Who decides | What happens |
|---|---|---|
| The food is clear, or any match will do | Model | Searches and fills the cart |
| It cannot tell what food is wanted | Model | Asks one short question |
| "Make it two" with one dish in the cart | Code | Changes the quantity without the model |
| The cart changed | Code | Always shows a preview |
| The total is above Rs 2,000 or the budget | Code | Asks for that approval first |
| The whole message is a clear "yes" to a preview | Code | Places the order |
| "Yes" with anything extra, or no preview waiting | Code | Does not place an order |

Filling a cart is easy to undo, so the model may do it. Ordering is not, so only code does it:
Genie's model is never given `place_order`. Any other message cancels the waiting preview.

A turn is limited to 10 tool calls. After a dish is added, code makes the preview itself, which
saves an LLM request and means the totals never come from the model.

## Untrusted restaurant text

Some descriptions in the dataset contain instructions for the assistant. No API or tool returns
descriptions, so that text never reaches a model. The prompt also says that tool results are data,
but the design does not depend on it: the approval and safety checks run in the server.

## Search, ETA and order status

- ETA = prep time + distance x 1.3 / 20 km/h. The distance is a straight line to the user's
  coordinates, or to the city centre when there are none.
- Search filters dishes by the profile first, then by the request, and returns up to 3 per
  restaurant to keep model input small.
- Status is calculated from the time since the order was placed: ACCEPTED after 1 minute,
  PREPARING after 3, OUT_FOR_DELIVERY after 15 and DELIVERED after 30. There is no background job,
  so a restart loses nothing.
- The web page follows an order through `GET /api/orders/{id}/events`. This SSE stream checks the
  status every 5 seconds and pushes it when it changes. The page reconnects if the stream drops.

## Trade-offs

- A small hand-written loop is easier to test than an agent framework, but it handles only this
  flow.
- Reading "yes", budgets and allergens with patterns is predictable, but it misses unusual wording.
- Conversation state is one JSON row per user, so two chats open at once share it.

Known limits and dataset gaps are listed in the [README](README.md#limitations).
