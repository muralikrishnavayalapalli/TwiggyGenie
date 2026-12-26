import json
from pathlib import Path

from sqlalchemy.dialects.postgresql import insert

from app.db.models import Dish, Restaurant
from app.db.session import SessionLocal

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


def load_json(name: str) -> list[dict]:
    return json.loads((DATA_DIR / name).read_text(encoding="utf-8"))


def seed() -> None:
    restaurants = load_json("restaurants.json")
    dishes = load_json("dishes.json")
    with SessionLocal.begin() as session:
        session.execute(
            insert(Restaurant)
            .values(restaurants)
            .on_conflict_do_update(
                index_elements=["id"],
                set_={
                    key: insert(Restaurant).excluded[key] for key in restaurants[0] if key != "id"
                },
            )
        )
        session.execute(
            insert(Dish)
            .values(dishes)
            .on_conflict_do_update(
                index_elements=["id"],
                set_={key: insert(Dish).excluded[key] for key in dishes[0] if key != "id"},
            )
        )


if __name__ == "__main__":
    seed()
