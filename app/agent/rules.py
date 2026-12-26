"""Decisions that must not depend on the model."""

import re

_YES = {"yes", "yeah", "yep", "confirm", "place", "go", "haan"}
_FILLER = {"ok", "okay", "sure", "please", "it", "the", "order", "ahead", "my", "this"}
_BUDGET = re.compile(
    r"\b(?:under|below|within|less than|at most|not more than|budget(?: of| is)?)"
    r"\s*(?:₹|rs\.?|inr)?\s*(\d{2,6})\b(?!\s*min)",
    re.IGNORECASE,
)


def is_clear_yes(text: str) -> bool:
    """True only when the whole message is an approval. Anything extra means no."""
    words = re.findall(r"[^\s,.!]+", text.lower())
    return bool(words) and set(words) <= _YES | _FILLER and bool(set(words) & _YES)


def stated_budget(text: str) -> int | None:
    match = _BUDGET.search(text)
    return int(match.group(1)) if match else None
