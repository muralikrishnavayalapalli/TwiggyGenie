# Architecture

## Request and data flow

```mermaid
flowchart TD
    User[User / MCP client] -->|Bearer token| API[FastAPI routes]
    API --> Chat[POST /api/chat SSE]
    Chat --> Agent[Hand-written agent loop]
    Agent --> LLM[OpenAI-compatible chat completions]
    Agent -->|Official MCP SDK client + user's token| MCP[/mcp Streamable HTTP]
    MCP --> Tools[Authenticated MCP tools]
    API --> Services[Shared commerce service layer]
    Tools --> Services
    Services --> DB[(PostgreSQL)]
    Chat -->|Conversation state per user| DB
    Agent -->|text, tool_call, tool_result, cart, error| User
```

## Key decisions

- **FastAPI and MCP share commerce services.** HTTP routes and MCP tools use the same application service layer and PostgreSQL persistence; the agent calls the application's own `/mcp` endpoint rather than invoking order services directly.
- **Official MCP SDK client.** The agent uses `ClientSession` with the SDK's Streamable HTTP transport and forwards the user's bearer token.
- **Hand-written tool loop.** `app/agent/loop.py` selects exposed tools, processes model tool calls, and caps a turn at 10 tool calls. No agent framework is used.
- **OpenAI-compatible provider.** `app/agent/llm.py` sends chat-completion requests to configured `LLM_BASE_URL`, with `LLM_API_KEY` and `LLM_MODEL`. The default base URL is Groq's OpenAI-compatible API.
- **Approval is code-controlled.** `place_order` is excluded from model-callable tools. Code places an order only after a pending preview and a clear affirmative user message. Budget and high-value approval flags are requested through the preview flow.
- **User-scoped auth and state.** The MCP endpoint validates bearer tokens; chat loads and saves conversation state by user ID in PostgreSQL. MCP is configured for stateless HTTP to avoid session identity leakage.
- **SSE chat transport.** `POST /api/chat` streams JSON data frames for agent text and structured tool/cart/error events. It does not return a single JSON chat response.
- **Prompt injection boundary.** The agent prompt treats tool results as data and says not to follow instructions embedded in them; this is a prompt-level instruction, not a claim of comprehensive adversarial-proofing.

## Current limits

- The committed `evals/results.md` currently says the evaluation has not run; it does not substantiate task success, token totals, or cost.
- The current evaluation runner's event parsing and success criteria need validation against deployed stream behavior before its metrics are treated as reliable task-completion evidence.
- Allergen metadata cannot guarantee protection from cross-contamination.
- Web chat at `/` is served from `app/web/index.html` and supports sign-up, log-in, chat, tool trace, and cart display.
- The MCP server exposes 9 tools: `search_restaurants`, `get_menu`, `add_to_cart`, `update_cart_item`, `view_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order.
