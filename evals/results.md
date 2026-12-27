# Genie eval results

**Status: not run yet.** Run `python evals/run.py` against the deployed service
with `BASE_URL` configured to generate measured results in this file.

No success rate, violation count, latency, token usage, or cost is recorded until a
real evaluation run completes. The runner judges order outcomes from persisted
`GET /api/orders` snapshots and expectations in `data/intents.json`, not from
assistant text. Token usage and cost remain unavailable unless the deployed chat
SSE exposes usage and verified provider pricing is configured.