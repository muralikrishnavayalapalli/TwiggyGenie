# Twiggy Genie

Food-ordering backend with a FastAPI API, authenticated MCP tools, and a streamed Genie chat agent. Live service: https://twiggygenie-4o2k.onrender.com

## Local setup

Requires Python 3.12 and PostgreSQL. Configure `.env` from `.env.example`, including `DATABASE_URL` and the LLM settings:

```sh
pip install -e ".[dev]"
alembic upgrade head
python -m app.db.seed
uvicorn app.main:app --reload
```

Health endpoint: `GET /api/health`.

## Test token

For an evaluation profile, POST `/api/eval/token` with JSON such as:

```json
{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}
```

The response contains a bearer `token`. Use it as `Authorization: Bearer <token>` for authenticated API, chat, and MCP requests. This endpoint creates a fresh eval user; it is for testing, not public production authentication.

## Chat API

Send `POST /api/chat` with `{"message":"Find a vegetarian meal under 300"}` and the bearer header. The response is Server-Sent Events (SSE), with JSON data events such as text, tool_call, tool_result, cart, and error. Conversation state is stored per user in PostgreSQL.

## MCP client

MCP endpoint: `https://twiggygenie-4o2k.onrender.com/mcp` (local: `http://localhost:8000/mcp`). Configure a Streamable HTTP MCP client with this URL and an `Authorization: Bearer <token>` custom header. Example generic client configuration:

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggygenie-4o2k.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer YOUR_EVAL_TOKEN"
      }
    }
  }
}
```

Use a fresh token from `/api/eval/token`; replace the placeholder locally and do not commit tokens.

## Evaluation

The current committed `evals/results.md` says **not run yet**; it contains no measured success rate, violations, latency, token usage, or cost. Do not treat metrics from an uncommitted report or a no-op response as verified task success. Run `python evals/run.py` with `BASE_URL` set to the deployed service to produce a report.

## Limitations

- Web chat is available at `/` with sign-up, log-in, chat, tool trace, and cart UI (`app/web/index.html`).
- The MCP server exposes 9 tools: `search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order`.
- Evaluation results are pending in the repository. The runner's current report may not establish task fulfillment if no orders or SSE events are observed.
- Token usage and cost are unavailable unless actual usage metadata and verified provider prices are supplied.
- Menu allergen data does not guarantee prevention of kitchen cross-contamination.
- The eval-token endpoint creates test users and should not be exposed as an unrestricted production feature.
