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
