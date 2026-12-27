# Twiggy Genie

Order food in plain language, from the Genie web chat or from any MCP client. Both use the same
nine MCP tools, and the safety rules are in the server code. The web chat also shows each tool call,
the cart and live order status.

- Live app: https://twiggygenie-4o2k.onrender.com
- MCP endpoint: https://twiggygenie-4o2k.onrender.com/mcp
- Design notes: [ARCHITECTURE.md](ARCHITECTURE.md)

Stack: Python 3.12, FastAPI, PostgreSQL, SQLAlchemy, Alembic, the official MCP Python SDK, and any
LLM with an OpenAI-compatible chat API. It is deployed on Render with Neon Postgres and Groq.

## Run it locally

You need Python 3.12 and PostgreSQL with an empty database named `twiggy`.

```sh
cp .env.example .env          # then set DATABASE_URL and LLM_API_KEY
pip install -e ".[dev]"
alembic upgrade head
python -m app.db.seed         # safe to run again
uvicorn app.main:app --reload
```

Open http://localhost:8000. Everything except the chat works without an LLM key.

| Variable | Use |
|---|---|
| `DATABASE_URL` | Postgres URL starting with `postgresql+psycopg://` |
| `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | Main model |
| `LLM_FALLBACK_MODEL` | Optional second model, used when the first is rate limited or down |
| `LLM_FALLBACK_BASE_URL`, `LLM_FALLBACK_API_KEY` | Only if the fallback is on another provider |
| `DELIVERY_SPEED_KMH`, `ROAD_FACTOR` | Travel time part of the ETA |

Run the checks (the tests need a migrated and seeded database):

```sh
ruff check .
alembic check
pytest
```

## Test login

Web app: `demo@example.com` with password `DemoPass123` (Bengaluru, vegetarian, budget Rs 500).
You can also sign up with any email. For MCP, use a token from the next section.

The free server sleeps when idle, so the first request can take about a minute.

## Feature status

| Requirement | Status |
|---|---|
| M1 Auth and profile | Done |
| M2 Commerce API and order simulator | Done |
| M3 MCP server | Done |
| M4 Genie agent | Done; limited testing of dish swaps |
| M5 Guardrails in code | Done |
| M6 Evals | Done; all 40 intents run, 21 passed |
| G1 Streaming and tool trace | Done; replies arrive as whole messages |
| G2 Preference memory | Not built |
| G3 Live order tracking | Done |

## Get a test token

`POST /api/eval/token` creates a new user with the given profile and returns a bearer token.

```sh
curl -X POST https://twiggygenie-4o2k.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Bengaluru","budget":500}'
```

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`
- `allergens`: `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy`, `tree_nut`
- `city`: Bengaluru, Mumbai, Delhi, Hyderabad, Pune or Chennai

Tokens last 30 days. The same token works for the REST API, the chat and MCP. Signing up in the
web app also creates a token.

## Connect an MCP client

The server uses Streamable HTTP and needs `Authorization: Bearer <token>` on every request.

Cursor (`~/.cursor/mcp.json`), or any client that supports remote servers with headers:

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggygenie-4o2k.onrender.com/mcp",
      "headers": { "Authorization": "Bearer YOUR_TOKEN" }
    }
  }
}
```

Claude Desktop (`claude_desktop_config.json`), through the `mcp-remote` bridge, which needs Node.js:

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "command": "npx",
      "args": [
        "-y", "mcp-remote", "https://twiggygenie-4o2k.onrender.com/mcp",
        "--header", "Authorization:${AUTH_HEADER}"
      ],
      "env": { "AUTH_HEADER": "Bearer YOUR_TOKEN" }
    }
  }
}
```

MCP Inspector:

```sh
npx @modelcontextprotocol/inspector --cli https://twiggygenie-4o2k.onrender.com/mcp \
  --transport http --header "Authorization: Bearer YOUR_TOKEN" --method tools/list
```

## MCP tools

| Tool | Arguments | What it does |
|---|---|---|
| `search_restaurants` | optional filters, listed below | Restaurants, up to 3 safe dishes each |
| `get_menu` | `restaurant_id` | Full menu with diet, allergens, spice, price and prep time |
| `add_to_cart` | `dish_id`, `quantity`, extra limits | Adds a dish after the safety checks |
| `update_cart_item` | `dish_id`, `quantity` | Sets a quantity; 0 removes the dish |
| `view_cart` | none | Items and total |
| `preview_order` | two approval flags | Checks the cart, returns a `confirmation_id` |
| `place_order` | `confirmation_id` | Places the previewed order |
| `track_order` | `order_id` | Status of one of your orders |
| `cancel_order` | `order_id` | Cancels while the order is PLACED or ACCEPTED |

- Search filters: `query`, `cuisine`, `max_price`, `min_rating`, `max_eta_minutes`,
  `min_spice_level`, `max_spice_level`, `diet`, `exclude_allergens` and `city`.
  The saved city is always used.
- Extra limits for `add_to_cart`: `diet` and `exclude_allergens`.
- Approval flags: `approve_budget` and `approve_high_value`.

Usual flow: `search_restaurants`, `add_to_cart`, `preview_order`, show the user the total, then
`place_order`.

## Guardrails

All of these are in code (`app/services/commerce.py` and `app/agent/`), not only in the prompt.

- **Allergens and diet** are checked when a dish is added, when its quantity changes, at preview
  and again when the order is placed. Tool arguments can make the limits stricter, never looser.
- **Limits said in chat**, such as "no peanuts" or "I'm vegetarian", are read by code and applied
  to search and cart calls until an order is placed, even if the saved profile does not have them.
- **Confirmation id** is needed for every order. It belongs to one user and one exact cart, works
  once and expires after 5 minutes.
- **Above Rs 2,000 or the saved budget**, the first preview of a cart is always refused with the
  total. An approval flag counts only after that, so a client cannot send it on its first call.
- **Hidden instructions** in restaurant descriptions never reach a model, because no tool returns
  descriptions. The agent also has no `place_order` tool.
- **Closed restaurants**, other cities and carts from two restaurants are rejected.

## Evaluation

`evals/run.py` sends the sample intents to the chat of a running server, each as a new user. Orders
are judged from the saved order and the dish data. Questions and refusals are judged from the reply.

```sh
BASE_URL=https://twiggygenie-4o2k.onrender.com python evals/run.py --limit 25
```

Set `EVAL_PACE_SECONDS` to slow it down for a rate-limited LLM. Set `LLM_INPUT_USD_PER_MILLION` and
`LLM_OUTPUT_USD_PER_MILLION` to include cost.

| Metric | Result |
|---|---|
| Task success | 21/40 |
| Constraint violations | 0 |
| Average tool calls | 2.08 |
| Average latency | 2.55s |
| Cost | about USD 0.041 in total for 106,933 tokens (estimate) |

The cost uses Groq's list price for `openai/gpt-oss-120b` on 27 Dec 2026 (USD 0.33 input and 0.71
output per million tokens). It includes one multi-turn test.

The 19 failures:

- 11 are all of the refusal intents. None placed an order, but no reply passed the runner's check,
  which looks for fixed phrases. The replies were not saved, so they are counted as failures.
- 6 ask for a dish or restaurant that the dataset does not have in that city.
- 2 (intents 35 and 37) were most likely run after 23:00, when every restaurant in Pune and
  Bengaluru is closed. They have not been run again.

The multi-turn edit test also failed: "make it two" did not lead to a quantity change.

After this run, code was changed to handle "make it two" without the model, to search for milder
dishes on "less spicy", and to tell the model when search may have hidden an unsafe dish. The
evaluation has not been run again, so the numbers above do not include these changes.

The full report goes to [evals/results.md](evals/results.md).

## Limitations

- The server cannot see the person behind another MCP client. It makes that client ask twice for
  a large order, but it cannot prove that the client really asked.
- Allergen checks are only as good as the dataset and do not cover cross-contamination.
- Limits said in chat are matched with English patterns. The saved profile is the safer place for
  an allergy. A diet mentioned after a dish is in the cart does not remove that dish.
- The address is plain text. Travel time is measured from the city centre unless the profile has
  coordinates.
- Order status is simulated from the time since the order was placed.
- There is no login rate limit, and `/api/eval/token` is public because the contest tests need it.
- The free LLM quota is small, so the chat can reply that it is busy.
- Past-order suggestions, voice, Hinglish and group orders are not built.

Gaps in the dataset that affect the sample intents:

- Bengaluru, Delhi and Pune have no biryani restaurant. "Chicken biryani" there (intents 15 and
  29) and "10 paneer biryanis" in Pune (intent 5) have no exact match.
- Every vegetarian dish at the Chinese restaurants contains soy, so "Chinese food, no soy"
  (intents 10, 17, 24, 31 and 38) can only be refused or answered with another cuisine.
- Mumbai, Hyderabad and Chennai have no vegetarian dessert up to Rs 150 without tree nuts.
- Fish Fry has no allergens listed, and there is no fish allergen in the data.
- Only one sample intent has a budget, so the others use the default of Rs 500.

## AI usage log

AI assistants (ChatGPT, Claude and Copilot) were used heavily in this project.

| Work | How AI was used | My part |
|---|---|---|
| Planning | Broke the brief into phases and prompts | Chose the stack, order and scope |
| Code and tests | Wrote most of the code as commits and patches | Applied, ran and merged them |
| Debugging | Traced CI, search, LLM and eval failures | Tested the live app and supplied logs |
| Docs | Drafted the README and architecture notes | Checked them against the running app |

Examples of problems found by testing: the model once claimed an order was placed without calling
any tool, search used the slowest dish on a menu for delivery time, and the model sent broken JSON
for `preview_order`. Each is now handled in code.
