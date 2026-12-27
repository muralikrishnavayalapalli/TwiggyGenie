import importlib.util
from pathlib import Path

from app.agent.loop import compact

spec = importlib.util.spec_from_file_location(
    "eval_run", Path(__file__).parents[1] / "evals" / "run.py"
)
eval_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_run)

BUSY = {"messages": ["The assistant is busy. Please try again in a minute."]}


def test_rate_limit_is_retried_once(monkeypatch):
    monkeypatch.setattr(eval_run.time, "sleep", lambda seconds: None)
    answers = [BUSY, {"messages": []}]
    assert eval_run.with_retry(lambda: answers.pop(0)) == {"messages": []}
    assert eval_run.rate_limited(BUSY)


def test_search_results_sent_to_the_model_are_capped():
    rows = [{"name": f"r{n}", "is_open": True, "rating": n} for n in range(9)]
    assert compact("search_restaurants", rows).count('"name"') == 4


def test_jain_diet_requires_jain_friendly_metadata():
    intent = {"profile": {"diet": "jain"}, "expect": {"diet_ok": True}}
    order = [{"total": 100, "items": [{"dish_id": "D0001"}]}]
    result = eval_run.check_intent(intent, [], order, approved=True)
    assert any("violates jain diet" in item for item in result["safety_violations"])
