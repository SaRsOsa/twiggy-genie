"""Idempotent seeder for Twiggy Genie restaurants and dishes."""

from __future__ import annotations

import json
from pathlib import Path

from backend.config import DISHES_JSON, RESTAURANTS_JSON
from backend.db.schema import connection_ctx, init_schema

UPSERT_RESTAURANT_SQL = """
INSERT INTO restaurants (
    id, name, city, cuisine, description, lat, lng, rating, open_hours, is_open, price_band
) VALUES (
    %(id)s, %(name)s, %(city)s, %(cuisine)s, %(description)s,
    %(lat)s, %(lng)s, %(rating)s, %(open_hours)s, %(is_open)s, %(price_band)s
)
ON CONFLICT (id) DO UPDATE SET
    name = EXCLUDED.name,
    city = EXCLUDED.city,
    cuisine = EXCLUDED.cuisine,
    description = EXCLUDED.description,
    lat = EXCLUDED.lat,
    lng = EXCLUDED.lng,
    rating = EXCLUDED.rating,
    open_hours = EXCLUDED.open_hours,
    is_open = EXCLUDED.is_open,
    price_band = EXCLUDED.price_band
"""

UPSERT_DISH_SQL = """
INSERT INTO dishes (
    id, restaurant_id, name, veg_type, jain_friendly,
    spice_level, allergens, price, prep_minutes, rating
) VALUES (
    %(id)s, %(restaurant_id)s, %(name)s, %(veg_type)s, %(jain_friendly)s,
    %(spice_level)s, %(allergens)s, %(price)s, %(prep_minutes)s, %(rating)s
)
ON CONFLICT (id) DO UPDATE SET
    restaurant_id = EXCLUDED.restaurant_id,
    name = EXCLUDED.name,
    veg_type = EXCLUDED.veg_type,
    jain_friendly = EXCLUDED.jain_friendly,
    spice_level = EXCLUDED.spice_level,
    allergens = EXCLUDED.allergens,
    price = EXCLUDED.price,
    prep_minutes = EXCLUDED.prep_minutes,
    rating = EXCLUDED.rating
"""


def seed_database(
    restaurants_path: Path = RESTAURANTS_JSON,
    dishes_path: Path = DISHES_JSON,
    dsn: str | None = None,
) -> dict[str, int]:
    """Load dataset JSON files and upsert into Neon Postgres idempotently."""
    restaurants = json.loads(restaurants_path.read_text(encoding="utf-8"))
    dishes = json.loads(dishes_path.read_text(encoding="utf-8"))

    with connection_ctx(dsn) as conn:
        init_schema(conn)
        with conn.cursor() as cur:
            cur.executemany(UPSERT_RESTAURANT_SQL, restaurants)
            cur.executemany(UPSERT_DISH_SQL, dishes)
            cur.execute("SELECT COUNT(*) AS cnt FROM restaurants")
            r_count = int(cur.fetchone()["cnt"])
            cur.execute("SELECT COUNT(*) AS cnt FROM dishes")
            d_count = int(cur.fetchone()["cnt"])
        conn.commit()

    return {"restaurants": r_count, "dishes": d_count}


def main() -> None:
    counts = seed_database()
    print(f"restaurants: {counts['restaurants']}")
    print(f"dishes: {counts['dishes']}")


if __name__ == "__main__":
    main()
