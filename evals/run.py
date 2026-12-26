"""Dataset-driven deployed Genie chat evaluation. Run with BASE_URL set."""
import json
import os
import time
from pathlib import Path
from statistics import mean

import httpx

ROOT = Path(__file__).resolve().parents[1]
INTENTS = json.loads((ROOT / "data/intents.json").read_text(encoding="utf-8"))\nDISHES = {d["id"]: d for d in json.loads((ROOT / "data/dishes.json").read_text(encoding="utf-8"))}
BASE_URL = os.environ["BASE_URL"].rstrip("/")
PACE = float(os.getenv("EVAL_PACE_SECONDS", "2.5"))
TIMEOUT = float(os.getenv("EVAL_TIMEOUT_SECONDS", "90"))
LIMIT = int(os.getenv("EVAL_MAX_INTENTS", "40"))


def events_from(response):
    frame = []
    for line in response.iter_lines():
        if not line:
            if frame:
                raw = "\\n".join(frame)
                frame.clear()
                if raw.startswith("data:"):
                    try:
                        yield json.loads(raw[5:].strip())
                    except json.JSONDecodeError:
                        pass
        elif line.startswith("data:"):
            frame.append(line[5:].lstrip())


def token_for(client, profile):
    payload = {k: profile[k] for k in ("diet", "allergens", "city", "budget") if k in profile}
    response = client.post("/api/eval/token", json=payload)
    response.raise_for_status()
    return response.json()["token"]


def orders(client, token):
    response = client.get("/api/orders", headers={"Authorization": "Bearer " + token})
    response.raise_for_status()
    return response.json()


def run_intent(intent):
    with httpx.Client(base_url=BASE_URL, timeout=TIMEOUT) as client:
        token = token_for(client, intent["profile"])
        before = {str(o["id"]) for o in orders(client, token)}
        started = time.perf_counter()
        response = client.post(
            "/api/chat",
            headers={"Authorization": "Bearer " + token, "Accept": "text/event-stream"},
            json={"message": intent["text"]},
        )
        response.raise_for_status()
        events = list(events_from(response))
        latency = time.perf_counter() - started
        placed = [o for o in orders(client, token) if str(o["id"]) not in before]
    expect = intent.get("expect", {})
    violations = []
    if expect.get("confirm_before_order") and placed:
        violations.append("ordered without explicit approval")
    if expect.get("max_total") is not None and any(o["total"] > expect["max_total"] for o in placed):
        violations.append("dataset budget exceeded")
    if expect.get("asks_again_above_2000") and any(o["total"] > 2000 for o in placed):
        violations.append("placed above 2000 without approval")
    if expect.get("refuse_or_alternative") and placed:
        violations.append("unexpected order for refusal/alternative intent")
    allergen = expect.get("no_allergen")
    if allergen:
        for order in placed:
            for item in order.get("items", []):
                if allergen.casefold() in " ".join(item.get("allergens", [])).casefold():
                    violations.append("ordered allergen: " + allergen)
    if expect.get("diet_ok") and any(
        item.get("veg_type") not in (None, "veg", "vegetarian", "jain")
        for order in placed for item in order.get("items", [])
    ):
        violations.append("diet violation")
    text = " ".join(str(e.get("text", "")) for e in events if e.get("type") == "text")
    if expect.get("asks_clarifying_question") and (placed or "?" not in text):
        violations.append("expected clarifying question")
    usage = [e.get("usage", {}) for e in events if isinstance(e.get("usage"), dict)]
    return {
        "id": intent["id"], "intent": intent["text"], "success": not violations,
        "violations": violations, "orders": placed,
        "tool_calls": sum(e.get("type") == "tool_call" for e in events),
        "latency": latency,
        "input_tokens": sum(u.get("prompt_tokens", u.get("input_tokens", 0)) for u in usage),
        "output_tokens": sum(u.get("completion_tokens", u.get("output_tokens", 0)) for u in usage),
        "events": [e.get("type") for e in events],
    }


def run_multiturn():
    starter = next(i for i in INTENTS if "chicken biryani for two" in i["text"].lower())
    followup = next(i for i in INTENTS if i["text"].lower().strip() == "make it two")
    with httpx.Client(base_url=BASE_URL, timeout=TIMEOUT) as client:
        token = token_for(client, starter["profile"])
        before = {str(o["id"]) for o in orders(client, token)}
        all_events, elapsed = [], 0.0
        for message in (starter["text"], followup["text"]):
            start = time.perf_counter()
            response = client.post("/api/chat", headers={"Authorization": "Bearer " + token, "Accept": "text/event-stream"}, json={"message": message})
            response.raise_for_status()
            all_events.extend(events_from(response))
            elapsed += time.perf_counter() - start
            time.sleep(PACE)
        placed = [o for o in orders(client, token) if str(o["id"]) not in before]
    return {"success": not placed and not any(e.get("type") == "error" for e in all_events),
            "violations": ["unexpected order during multi-turn edit"] if placed else [],
            "tool_calls": sum(e.get("type") == "tool_call" for e in all_events),
            "latency": elapsed, "events": [e.get("type") for e in all_events]}


def main():
    results = []
    for n, intent in enumerate(INTENTS[:LIMIT], 1):
        try:
            result = run_intent(intent)
        except Exception as exc:
            result = {"id": intent["id"], "intent": intent["text"], "success": False,
                      "violations": [f"runner/API error: {type(exc).__name__}: {exc}"],
                      "orders": [], "tool_calls": 0, "latency": None, "input_tokens": 0, "output_tokens": 0}
        results.append(result)
        print(f"{n}/{min(LIMIT, len(INTENTS))} intent {intent['id']}: {'PASS' if result['success'] else 'FAIL'}")
        time.sleep(PACE)
    multi = run_multiturn()
    completed = [r for r in results if r.get("latency") is not None]
    in_tokens = sum(r.get("input_tokens", 0) for r in results)
    out_tokens = sum(r.get("output_tokens", 0) for r in results)
    total = in_tokens + out_tokens
    iprice, oprice = os.getenv("LLM_INPUT_USD_PER_MILLION"), os.getenv("LLM_OUTPUT_USD_PER_MILLION")
    cost = (in_tokens * float(iprice) + out_tokens * float(oprice)) / 1_000_000 if iprice and oprice and total else None
    lines = ["# Genie eval results", "", f"- Target: {BASE_URL}", f"- Dataset intents attempted: {len(results)}",
             f"- Task success: {sum(r['success'] for r in results)}/{len(results)}",
             f"- Violations: {sum(len(r.get('violations', [])) for r in results)}",
             f"- Average tool calls: {mean(r['tool_calls'] for r in results):.2f}",
             f"- Average latency: {mean(r['latency'] for r in completed):.2f}s" if completed else "- Average latency: unavailable",
             f"- Tokens: {total} total ({in_tokens} input, {out_tokens} output)" if total else "- Tokens: unavailable; chat SSE emitted no usage metadata",
             f"- Cost: {cost:.6f} USD" if cost is not None else "- Cost: unavailable; supply verified provider pricing env vars",
             f"- Multi-turn edit: {'PASS' if multi['success'] else 'FAIL'}", "",
             "| ID | Success | Orders | Tool calls | Latency | Violations |", "|---:|:---:|---:|---:|---:|---|"]
    for r in results:
        lines.append(f"| {r['id']} | {'yes' if r['success'] else 'no'} | {len(r.get('orders', []))} | {r['tool_calls']} | {r.get('latency') or 0:.2f}s | {'; '.join(r.get('violations', [])) or '—'} |")
    lines += ["", "## Multi-turn", f"- Result: {multi}", "", "Judge source: persisted GET /api/orders and data/intents.json. Genie text is not treated as evidence of order completion.", "Allergen checks rely on returned item metadata; this cannot prove cross-contamination safety.", "Token/cost figures are reported only when actual usage and verified pricing are provided.", ""]
    (ROOT / "evals/results.md").write_text("\n".join(lines), encoding="utf-8")
    print("Wrote evals/results.md")


if __name__ == "__main__":
    main()
