import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "eval_scoring", Path(__file__).parents[1] / "evals" / "run.py"
)
eval_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_run)

PREVIEW = [
    {"type": "tool_result", "name": "preview_order", "ok": True},
    {"type": "text", "text": "Total: Rs 92. Reply yes to place this order."},
]
PLACED = [{"type": "text", "text": "Order placed."}]


@pytest.mark.parametrize(("total", "success"), [(92, True), (900, False)])
def test_run_intent_scores_the_placed_order(monkeypatch, total, success):
    chats = iter([(PREVIEW, 1.0), (PLACED, 1.0)])
    order = {"id": "o1", "total": total, "items": [{"dish_id": "D0001"}]}
    snapshots = iter([[], [], [order]])
    monkeypatch.setattr(eval_run, "PACE", 0)
    monkeypatch.setattr(eval_run, "token_for", lambda client, profile: "t")
    monkeypatch.setattr(eval_run, "send_chat", lambda client, token, text: next(chats))
    monkeypatch.setattr(eval_run, "orders", lambda client, token: next(snapshots))
    intent = {
        "id": 1,
        "profile": {"diet": "nonveg", "allergens": []},
        "text": "a masala dosa",
        "expect": {"confirm_before_order": True, "max_total": 300},
    }
    assert eval_run.run_intent(intent)["success"] is success


def test_report_includes_tokens_cost_and_latency(tmp_path, monkeypatch):
    usage = {"type": "usage", "usage": {"prompt_tokens": 1000, "completion_tokens": 100}}
    asked = [usage, {"type": "text", "text": "What would you like to eat?"}]
    monkeypatch.setattr(eval_run, "token_for", lambda client, profile: "t")
    monkeypatch.setattr(eval_run, "send_chat", lambda client, token, text: (asked, 2.0))
    monkeypatch.setattr(eval_run, "orders", lambda client, token: [])
    monkeypatch.setattr(eval_run, "REPORT", tmp_path / "results.md")
    monkeypatch.setenv("LLM_INPUT_USD_PER_MILLION", "1")
    monkeypatch.setenv("LLM_OUTPUT_USD_PER_MILLION", "10")
    intent = {
        "id": 4,
        "profile": {"diet": "veg", "allergens": []},
        "text": "something nice",
        "expect": {"asks_clarifying_question": True},
    }
    result = eval_run.run_intent(intent)
    multi = {"success": True, "failed_checks": [], "safety_violations": [], "events": []}
    eval_run.write_report([result], multi)
    report = (tmp_path / "results.md").read_text(encoding="utf-8")
    assert "Tokens: 1100 total (1000 input, 100 output)" in report
    assert "Cost: 0.002000 USD" in report
    assert "Average latency: 2.00s" in report
