"""Decisions that must not depend on the model."""

import re

_YES = {"yes", "yeah", "yep", "confirm", "place", "go", "haan"}
_FILLER = {"ok", "okay", "sure", "please", "it", "the", "order", "ahead", "my", "this"}
_BUDGET = re.compile(
    r"\b(?:under|below|within|less than|at most|not more than|max(?:imum)?|up to"
    r"|budget(?: of| is)?)\s*(?:₹|rs\.?|inr)?\s*(\d{1,3}(?:,\d{2,3})+|\d{2,6})\b(?!\s*min)",
    re.IGNORECASE,
)
_ALLERGENS = {
    "dairy": r"dairy|milk|lactose",
    "egg": r"eggs?",
    "gluten": r"gluten|wheat",
    "peanut": r"peanuts?|groundnuts?|(?<!tree )nuts?",
    "shellfish": r"shellfish|prawns?|shrimps?|crabs?",
    "soy": r"soya?",
    "tree_nut": r"(?:tree )?nuts?|cashews?|almonds?",
}
_ANY = "|".join(_ALLERGENS.values())
_AVOID = re.compile(
    rf"\b(?:no|without|avoid|allergic to|allergy to|free (?:of|from))\s+(?:any\s+)?"
    rf"((?:(?:{_ANY})\b(?:\s*(?:,|and|or|&)\s*)*)+)"
    rf"|\b({_ANY})[\s-]*(?:free|allergy|allergies)\b"
)
_DIET = re.compile(
    r"\b(?:i am|i'm|im|we are|we're)\s+(?:an?\s+)?(?:pure\s+|strict\s+)?"
    r"(vegetarian|veg|jain|eggetarian)\b"
)


def is_clear_yes(text: str) -> bool:
    """True only when the whole message is an approval. Anything extra means no."""
    words = re.findall(r"[^\s,.!]+", text.lower())
    return bool(words) and set(words) <= _YES | _FILLER and bool(set(words) & _YES)


NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5}
_QUANTITY = re.compile(
    r"(?:please\s+)?(?:make it|change it to|only|just)\s+([1-9]\d?|one|two|three|four|five)"
    r"(?:\s+please)?[\s.!]*"
)


def quantity_only(text: str) -> int | None:
    """The number when the whole message is a quantity change, for example "make it two"."""
    match = _QUANTITY.fullmatch(text.strip().lower())
    return (NUMBERS.get(match.group(1)) or int(match.group(1))) if match else None


def stated_budget(text: str) -> int | None:
    match = _BUDGET.search(text)
    return int(match.group(1).replace(",", "")) if match else None


def stated_allergens(text: str) -> set[str]:
    """Allergens the user rules out in the message, for example "no peanuts or dairy"."""
    said = " ".join(part for match in _AVOID.findall(text.lower()) for part in match)
    return {name for name, words in _ALLERGENS.items() if re.search(rf"\b(?:{words})\b", said)}


def stated_diet(text: str) -> str | None:
    match = _DIET.search(text.lower().replace("’", "'"))
    if not match:
        return None
    return {"vegetarian": "veg"}.get(match.group(1), match.group(1))
