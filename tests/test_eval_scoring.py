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
