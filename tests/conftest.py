from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from app.clock import current_time
from app.main import app

LUNCH_TIME = datetime(2026, 12, 26, 13, 0, tzinfo=ZoneInfo("Asia/Kolkata"))


@pytest.fixture(autouse=True)
def frozen_clock():
    app.dependency_overrides[current_time] = lambda: LUNCH_TIME
    yield
    app.dependency_overrides.clear()
