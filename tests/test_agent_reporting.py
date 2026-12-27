import importlib.util
from pathlib import Path

from app.agent.loop import compact

spec = importlib.util.spec_from_file_location(
    "eval_run", Path(__file__).parents[1] / "evals" / "run.py"
)
eval_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_run)


class FakeResponse:
    def __init__(self, lines, status_code=200, text=""):
        self.lines = lines
        self.status_code = status_code
        self.text = text

    def iter_lines(self):
        return iter(self.lines)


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


def test_placed_order_checks_allergen_and_max_total():
    intent = {
        "profile": {"diet": "veg"},
        "expect": {"no_allergen": "peanut", "max_total": 150},
    }
    dish = next(
        item
        for item in eval_run.DISHES.values()
        if "peanut" in " ".join(item.get("allergens", [])).casefold()
    )
    order = [
        {
            "total": 200,
            "items": [{"dish_id": dish["id"]}],
        }
    ]
    result = eval_run.check_intent(intent, [], order, approved=True)
    assert any("allergen peanut" in item for item in result["safety_violations"])
    assert any("max_total" in item for item in result["safety_violations"])


def test_sse_parser_accepts_metadata_comments_and_multiline_data():
    response = FakeResponse(
        [
            ": keep-alive",
            "event: message",
            "id: 17",
            'data: {"type":',
            'data: "text", "text": "hello"}',
            "",
        ]
    )
    assert eval_run.events_from(response) == [{"type": "text", "text": "hello"}]


def test_sse_parser_rejects_malformed_json_and_empty_stream():
    malformed = eval_run.events_from(FakeResponse(["data: {bad", ""]))
    assert eval_run.event_errors(malformed)
    empty = eval_run.events_from(FakeResponse([": heartbeat", ""]))
    assert eval_run.event_errors(empty)


def test_http_errors_are_not_scored_as_success():
    class Client:
        def post(self, *args, **kwargs):
            return FakeResponse([], status_code=503, text="unavailable")

    events, _ = eval_run.send_chat(Client(), "token", "hello")
    result = eval_run.check_intent({"expect": {}}, events, [])
    assert eval_run.event_errors(events)
    assert not result["success"]


def test_order_intent_requires_successful_preview_and_order():
    intent = {
        "profile": {"diet": "veg"},
        "expect": {"confirm_before_order": True},
    }
    result = eval_run.check_intent(
        intent,
        [{"type": "text", "text": "Your order is ready."}],
        [],
    )
    assert not result["success"]
    assert any("preview_order" in check for check in result["failed_checks"])


def test_report_stays_unrun_without_results(tmp_path, monkeypatch):
    report = tmp_path / "results.md"
    monkeypatch.setattr(eval_run, "REPORT", report)
    eval_run.write_report(
        [],
        {"events": [], "success": False, "failed_checks": [], "safety_violations": []},
    )
    content = report.read_text(encoding="utf-8")
    assert "Status: not run yet" in content
    assert "Task success:" not in content
    assert "Cost:" not in content
