import importlib.util
from pathlib import Path

import httpx
import pytest

spec = importlib.util.spec_from_file_location(
    "eval_run", Path(__file__).parents[1] / "evals" / "run.py"
)
eval_run = importlib.util.module_from_spec(spec)
spec.loader.exec_module(eval_run)


class StubResponse:
    def __init__(self, status_code=200, payload=None, text=""):
        self.status_code = status_code
        self._payload = payload
        self.text = text

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise httpx.HTTPStatusError(
                f"HTTP {self.status_code}",
                request=httpx.Request("GET", "http://test"),
                response=httpx.Response(self.status_code),
            )


class StubClient:
    def __init__(self, response):
        self.response = response

    def post(self, *args, **kwargs):
        return self.response


def test_send_chat_turns_http_errors_into_error_events():
    response = StubResponse(502, text="upstream failure")
    events, latency = eval_run.send_chat(StubClient(response), "token", "hello")
    assert latency >= 0
    assert "HTTP 502" in eval_run.event_errors(events)[0]


def test_send_chat_propagates_timeouts_for_failure_accounting():
    class TimeoutClient:
        def post(self, *args, **kwargs):
            raise httpx.TimeoutException("request timed out")

    with pytest.raises(httpx.TimeoutException):
        eval_run.send_chat(TimeoutClient(), "token", "hello")


def test_order_snapshots_require_stable_order_ids():
    class Client:
        def get(self, *args, **kwargs):
            return StubResponse(payload=[{"total": 10}])

    with pytest.raises(RuntimeError, match="without an id"):
        eval_run.orders(Client(), "token")
