import socket
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest
import uvicorn

from app.clock import current_time
from app.config import settings
from app.main import app

LUNCH_TIME = datetime(2026, 12, 26, 13, 0, tzinfo=ZoneInfo("Asia/Kolkata"))


@pytest.fixture(autouse=True)
def frozen_clock():
    app.dependency_overrides[current_time] = lambda: LUNCH_TIME
    yield
    app.dependency_overrides.clear()


@pytest.fixture(scope="session")
def live_server():
    """One real server per run: the MCP session manager can only start once."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        settings.port = sock.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, port=settings.port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.05)
    yield f"http://127.0.0.1:{settings.port}"
    server.should_exit = True
    thread.join(timeout=5)


@pytest.fixture
def server(live_server, monkeypatch):
    monkeypatch.setattr("app.mcp.current_time", lambda: LUNCH_TIME)
    return live_server
