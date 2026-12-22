"""Neon Postgres schema and connection management.

Uses `prepare_threshold=None` for compatibility with Neon's PgBouncer pooler.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from backend.config import DATABASE_URL

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT UNIQUE,
    password_hash TEXT,
    name TEXT NOT NULL DEFAULT 'Guest',
    diet TEXT NOT NULL DEFAULT 'nonveg'
        CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens TEXT[] NOT NULL DEFAULT '{}',
    city TEXT NOT NULL,
    address TEXT NOT NULL,
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    default_budget INTEGER NOT NULL DEFAULT 500 CHECK (default_budget >= 0),
    is_eval BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS restaurants (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    city TEXT NOT NULL,
    cuisine TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    lat DOUBLE PRECISION NOT NULL,
    lng DOUBLE PRECISION NOT NULL,
    rating DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    open_hours TEXT NOT NULL DEFAULT '',
    is_open BOOLEAN NOT NULL DEFAULT TRUE,
    price_band INTEGER NOT NULL DEFAULT 2 CHECK (price_band BETWEEN 1 AND 3)
);

CREATE TABLE IF NOT EXISTS dishes (
    id TEXT PRIMARY KEY,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    veg_type TEXT NOT NULL CHECK (veg_type IN ('veg', 'egg', 'nonveg')),
    jain_friendly BOOLEAN NOT NULL DEFAULT FALSE,
    spice_level INTEGER NOT NULL DEFAULT 0 CHECK (spice_level BETWEEN 0 AND 5),
    allergens TEXT[] NOT NULL DEFAULT '{}',
    price INTEGER NOT NULL CHECK (price >= 0),
    prep_minutes INTEGER NOT NULL DEFAULT 15 CHECK (prep_minutes >= 0),
    rating DOUBLE PRECISION NOT NULL DEFAULT 0.0
);

CREATE TABLE IF NOT EXISTS cart_items (
    id BIGSERIAL PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    dish_id TEXT NOT NULL REFERENCES dishes(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id) ON DELETE CASCADE,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    notes TEXT NOT NULL DEFAULT '',
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (user_id, dish_id)
);

CREATE TABLE IF NOT EXISTS order_confirmations (
    confirmation_id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    cart_hash TEXT NOT NULL,
    subtotal INTEGER NOT NULL,
    delivery_fee INTEGER NOT NULL,
    taxes INTEGER NOT NULL,
    total INTEGER NOT NULL,
    eta_minutes INTEGER NOT NULL,
    requires_high_value_confirm BOOLEAN NOT NULL DEFAULT FALSE,
    expires_at TIMESTAMPTZ NOT NULL,
    used_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
    confirmation_id TEXT UNIQUE NOT NULL REFERENCES order_confirmations(confirmation_id),
    status TEXT NOT NULL DEFAULT 'PLACED'
        CHECK (status IN (
            'PLACED', 'ACCEPTED', 'PREPARING',
            'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED'
        )),
    status_step INTEGER NOT NULL DEFAULT 0,
    delivery_address TEXT NOT NULL,
    delivery_lat DOUBLE PRECISION NOT NULL,
    delivery_lng DOUBLE PRECISION NOT NULL,
    subtotal INTEGER NOT NULL,
    delivery_fee INTEGER NOT NULL,
    taxes INTEGER NOT NULL,
    total INTEGER NOT NULL,
    eta_minutes INTEGER NOT NULL,
    high_value_confirmed BOOLEAN NOT NULL DEFAULT FALSE,
    cancel_reason TEXT,
    placed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    cancelled_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS order_items (
    id BIGSERIAL PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    dish_id TEXT NOT NULL REFERENCES dishes(id),
    dish_name TEXT NOT NULL,
    unit_price INTEGER NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    line_total INTEGER NOT NULL,
    notes TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS chat_sessions (
    id TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT 'New order chat',
    pending_confirmation_id TEXT,
    pending_total INTEGER,
    pending_requires_high_value BOOLEAN NOT NULL DEFAULT FALSE,
    high_value_ack_confirmation_id TEXT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS chat_messages (
    id BIGSERIAL PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    role TEXT NOT NULL CHECK (role IN ('user', 'assistant')),
    content TEXT NOT NULL,
    tool_calls JSONB NOT NULL DEFAULT '[]'::jsonb,
    metadata JSONB NOT NULL DEFAULT '{}'::jsonb,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS group_orders (
    code TEXT PRIMARY KEY,
    host_user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    restaurant_id TEXT NOT NULL REFERENCES restaurants(id),
    status TEXT NOT NULL DEFAULT 'OPEN'
        CHECK (status IN ('OPEN', 'PLACED', 'CANCELLED')),
    expires_at TIMESTAMPTZ NOT NULL,
    order_id TEXT REFERENCES orders(id),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS group_order_items (
    id BIGSERIAL PRIMARY KEY,
    group_code TEXT NOT NULL REFERENCES group_orders(code) ON DELETE CASCADE,
    member_name TEXT NOT NULL,
    diet TEXT NOT NULL DEFAULT 'nonveg'
        CHECK (diet IN ('veg', 'jain', 'eggetarian', 'nonveg')),
    allergens TEXT[] NOT NULL DEFAULT '{}',
    dish_id TEXT NOT NULL REFERENCES dishes(id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_restaurants_city ON restaurants(city);
CREATE INDEX IF NOT EXISTS idx_restaurants_cuisine ON restaurants(cuisine);
CREATE INDEX IF NOT EXISTS idx_dishes_restaurant ON dishes(restaurant_id);
CREATE INDEX IF NOT EXISTS idx_dishes_veg_type ON dishes(veg_type);
CREATE INDEX IF NOT EXISTS idx_cart_items_user ON cart_items(user_id);
CREATE INDEX IF NOT EXISTS idx_order_confirmations_user ON order_confirmations(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id);
CREATE INDEX IF NOT EXISTS idx_chat_sessions_user ON chat_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_session ON chat_messages(session_id, id);
CREATE INDEX IF NOT EXISTS idx_chat_messages_user ON chat_messages(user_id, id);
CREATE INDEX IF NOT EXISTS idx_group_orders_host ON group_orders(host_user_id);
CREATE INDEX IF NOT EXISTS idx_group_order_items_code ON group_order_items(group_code, id);
"""


def get_connection(dsn: str | None = None) -> psycopg.Connection:
    """Open a psycopg3 connection configured for Neon pooler."""
    url = dsn or DATABASE_URL
    if not url:
        raise RuntimeError("DATABASE_URL is not configured.")
    return psycopg.connect(url, row_factory=dict_row, prepare_threshold=None)


@contextmanager
def connection_ctx(dsn: str | None = None) -> Iterator[psycopg.Connection]:
    """Context manager yielding a Neon pooler-safe psycopg3 connection."""
    conn = get_connection(dsn)
    try:
        yield conn
    finally:
        conn.close()


def init_schema(conn: psycopg.Connection | None = None, dsn: str | None = None) -> None:
    """Create all tables and indexes idempotently."""
    if conn is not None:
        with conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
        conn.commit()
        return

    with connection_ctx(dsn) as own_conn:
        with own_conn.cursor() as cur:
            cur.execute(SCHEMA_SQL)
        own_conn.commit()
