"""Storage abstraction with Neon Postgres and in-memory implementations.

All business logic and guardrails live in `backend/commerce/service.py` and
`backend/guardrails/checks.py`; stores only persist and retrieve records.
"""

from __future__ import annotations

import copy
import json
import uuid
from datetime import UTC, datetime
from typing import Any, Protocol

from backend.db.schema import connection_ctx


class StoreError(RuntimeError):
    """Raised on storage-level conflicts or missing entities."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _ensure_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


class Store(Protocol):
    # Users
    def create_user(self, user: dict[str, Any]) -> dict[str, Any]: ...
    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None: ...
    def get_user_by_email(self, email: str) -> dict[str, Any] | None: ...
    def update_user(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any] | None: ...

    # Catalog
    def list_restaurants(
        self,
        *,
        query: str | None = None,
        city: str | None = None,
        cuisine: str | None = None,
        open_only: bool = False,
        max_price_band: int | None = None,
        min_rating: float | None = None,
    ) -> list[dict[str, Any]]: ...
    def get_restaurant(self, restaurant_id: str) -> dict[str, Any] | None: ...
    def list_dishes_for_restaurant(self, restaurant_id: str) -> list[dict[str, Any]]: ...
    def get_dish(self, dish_id: str) -> dict[str, Any] | None: ...

    # Cart
    def get_cart_items(self, user_id: str) -> list[dict[str, Any]]: ...
    def upsert_cart_item(
        self,
        user_id: str,
        dish_id: str,
        restaurant_id: str,
        quantity: int,
        notes: str = "",
        *,
        add_to_existing: bool = True,
    ) -> dict[str, Any]: ...
    def remove_cart_item(self, user_id: str, dish_id: str) -> bool: ...
    def clear_cart(self, user_id: str) -> None: ...

    # Confirmations & orders
    def create_confirmation(self, confirmation: dict[str, Any]) -> dict[str, Any]: ...
    def get_confirmation(self, confirmation_id: str) -> dict[str, Any] | None: ...
    def finalize_order_atomic(
        self,
        *,
        confirmation_id: str,
        user_id: str,
        current_cart_hash: str,
        now: datetime,
        confirm_high_value: bool,
        order_payload: dict[str, Any],
        order_items: list[dict[str, Any]],
        high_value_threshold: int,
    ) -> dict[str, Any]: ...
    def get_order(self, order_id: str) -> dict[str, Any] | None: ...
    def list_order_items(self, order_id: str) -> list[dict[str, Any]]: ...
    def list_user_orders(self, user_id: str) -> list[dict[str, Any]]: ...
    def update_order(self, order_id: str, updates: dict[str, Any]) -> dict[str, Any] | None: ...

    # Chat sessions & messages
    def get_or_create_chat_session(
        self,
        user_id: str,
        session_id: str | None = None,
    ) -> dict[str, Any]: ...
    def update_chat_session(
        self,
        session_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None: ...
    def append_chat_message(
        self,
        session_id: str,
        user_id: str,
        role: str,
        content: str,
        *,
        tool_calls: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]: ...
    def list_chat_messages(
        self,
        user_id: str,
        session_id: str | None = None,
        *,
        limit: int = 40,
    ) -> list[dict[str, Any]]: ...

    # Group orders
    def create_group_order(self, group: dict[str, Any]) -> dict[str, Any]: ...
    def get_group_order(self, code: str) -> dict[str, Any] | None: ...
    def add_group_order_item(self, item: dict[str, Any]) -> dict[str, Any]: ...
    def list_group_order_items(self, code: str) -> list[dict[str, Any]]: ...
    def delete_group_order_item(self, code: str, item_id: int) -> bool: ...
    def finalize_group_order_atomic(
        self,
        *,
        code: str,
        host_user_id: str,
        now: datetime,
        confirmation_payload: dict[str, Any],
        order_payload: dict[str, Any],
        order_items: list[dict[str, Any]],
    ) -> dict[str, Any]: ...


class PostgresStore:
    """Neon Postgres-backed store using psycopg3 (`prepare_threshold=None`)."""

    def __init__(self, dsn: str | None = None) -> None:
        self._dsn = dsn

    def create_user(self, user: dict[str, Any]) -> dict[str, Any]:
        sql = """
        INSERT INTO users (
            id, email, password_hash, name, diet, allergens,
            city, address, lat, lng, default_budget, is_eval
        ) VALUES (
            %(id)s, %(email)s, %(password_hash)s, %(name)s, %(diet)s, %(allergens)s,
            %(city)s, %(address)s, %(lat)s, %(lng)s, %(default_budget)s, %(is_eval)s
        )
        RETURNING *
        """
        with connection_ctx(self._dsn) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, user)
                    row = cur.fetchone()
                conn.commit()
                return dict(row)
            except Exception as exc:
                conn.rollback()
                if "users_email_key" in str(exc) or "unique" in str(exc).lower():
                    raise StoreError(
                        "EMAIL_EXISTS",
                        "An account with this email already exists.",
                    ) from exc
                raise

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM users WHERE id = %s", (user_id,))
                row = cur.fetchone()
                return dict(row) if row else None

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM users WHERE LOWER(email) = LOWER(%s)", (email,))
                row = cur.fetchone()
                return dict(row) if row else None

    def update_user(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {"name", "diet", "allergens", "city", "address", "lat", "lng", "default_budget"}
        clean = {k: v for k, v in updates.items() if k in allowed}
        if not clean:
            return self.get_user_by_id(user_id)
        set_clauses = [f"{col} = %({col})s" for col in clean]
        set_clauses.append("updated_at = NOW()")
        sql = f"UPDATE users SET {', '.join(set_clauses)} WHERE id = %(id)s RETURNING *"
        params = {**clean, "id": user_id}
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    def list_restaurants(
        self,
        *,
        query: str | None = None,
        city: str | None = None,
        cuisine: str | None = None,
        open_only: bool = False,
        max_price_band: int | None = None,
        min_rating: float | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if city:
            clauses.append("LOWER(city) = LOWER(%s)")
            params.append(city)
        if cuisine:
            clauses.append("LOWER(cuisine) LIKE LOWER(%s)")
            params.append(f"%{cuisine}%")
        if open_only:
            clauses.append("is_open = TRUE")
        if max_price_band is not None:
            clauses.append("price_band <= %s")
            params.append(int(max_price_band))
        if min_rating is not None:
            clauses.append("rating >= %s")
            params.append(float(min_rating))
        if query:
            pattern = f"%{query}%"
            clauses.append(
                "(LOWER(name) LIKE LOWER(%s) OR LOWER(cuisine) LIKE LOWER(%s) "
                "OR LOWER(description) LIKE LOWER(%s))"
            )
            params.extend([pattern, pattern, pattern])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"SELECT * FROM restaurants {where_sql} ORDER BY rating DESC, id ASC"
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, params)
                return [dict(r) for r in cur.fetchall()]

    def get_restaurant(self, restaurant_id: str) -> dict[str, Any] | None:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM restaurants WHERE id = %s", (restaurant_id,))
                row = cur.fetchone()
                return dict(row) if row else None

    def list_dishes_for_restaurant(self, restaurant_id: str) -> list[dict[str, Any]]:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM dishes WHERE restaurant_id = %s ORDER BY id ASC",
                    (restaurant_id,),
                )
                return [dict(r) for r in cur.fetchall()]

    def get_dish(self, dish_id: str) -> dict[str, Any] | None:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM dishes WHERE id = %s", (dish_id,))
                row = cur.fetchone()
                return dict(row) if row else None

    def get_cart_items(self, user_id: str) -> list[dict[str, Any]]:
        sql = """
        SELECT
            ci.id,
            ci.user_id,
            ci.dish_id,
            ci.restaurant_id,
            ci.quantity,
            ci.notes,
            d.name AS dish_name,
            d.veg_type,
            d.jain_friendly,
            d.spice_level,
            d.allergens,
            d.price AS unit_price,
            d.prep_minutes,
            d.rating AS dish_rating
        FROM cart_items ci
        JOIN dishes d ON d.id = ci.dish_id
        WHERE ci.user_id = %s
        ORDER BY ci.id ASC
        """
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (user_id,))
                return [dict(r) for r in cur.fetchall()]

    def upsert_cart_item(
        self,
        user_id: str,
        dish_id: str,
        restaurant_id: str,
        quantity: int,
        notes: str = "",
        *,
        add_to_existing: bool = True,
    ) -> dict[str, Any]:
        if add_to_existing:
            sql = """
            INSERT INTO cart_items (user_id, dish_id, restaurant_id, quantity, notes)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (user_id, dish_id) DO UPDATE SET
                quantity = cart_items.quantity + EXCLUDED.quantity,
                notes = CASE
                    WHEN EXCLUDED.notes <> '' THEN EXCLUDED.notes
                    ELSE cart_items.notes
                END,
                updated_at = NOW()
            RETURNING *
            """
        else:
            sql = """
            INSERT INTO cart_items (user_id, dish_id, restaurant_id, quantity, notes)
            VALUES (%s, %s, %s, %s, %s)
            ON CONFLICT (user_id, dish_id) DO UPDATE SET
                quantity = EXCLUDED.quantity,
                notes = EXCLUDED.notes,
                updated_at = NOW()
            RETURNING *
            """
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (user_id, dish_id, restaurant_id, int(quantity), notes))
                row = cur.fetchone()
            conn.commit()
            return dict(row)

    def remove_cart_item(self, user_id: str, dish_id: str) -> bool:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM cart_items WHERE user_id = %s AND dish_id = %s",
                    (user_id, dish_id),
                )
                deleted = cur.rowcount > 0
            conn.commit()
            return deleted

    def clear_cart(self, user_id: str) -> None:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("DELETE FROM cart_items WHERE user_id = %s", (user_id,))
            conn.commit()

    def create_confirmation(self, confirmation: dict[str, Any]) -> dict[str, Any]:
        sql = """
        INSERT INTO order_confirmations (
            confirmation_id, user_id, cart_hash, subtotal, delivery_fee,
            taxes, total, eta_minutes, requires_high_value_confirm, expires_at
        ) VALUES (
            %(confirmation_id)s, %(user_id)s, %(cart_hash)s, %(subtotal)s, %(delivery_fee)s,
            %(taxes)s, %(total)s, %(eta_minutes)s, %(requires_high_value_confirm)s, %(expires_at)s
        )
        RETURNING *
        """
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, confirmation)
                row = cur.fetchone()
            conn.commit()
            return dict(row)

    def get_confirmation(self, confirmation_id: str) -> dict[str, Any] | None:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM order_confirmations WHERE confirmation_id = %s",
                    (confirmation_id,),
                )
                row = cur.fetchone()
                return dict(row) if row else None

    def finalize_order_atomic(
        self,
        *,
        confirmation_id: str,
        user_id: str,
        current_cart_hash: str,
        now: datetime,
        confirm_high_value: bool,
        order_payload: dict[str, Any],
        order_items: list[dict[str, Any]],
        high_value_threshold: int,
    ) -> dict[str, Any]:
        now_utc = _ensure_utc(now)
        with connection_ctx(self._dsn) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT * FROM order_confirmations WHERE confirmation_id = %s FOR UPDATE",
                        (confirmation_id,),
                    )
                    conf = cur.fetchone()
                    if conf is None:
                        raise StoreError(
                            "CONFIRMATION_NOT_FOUND",
                            "Invalid or unknown confirmation_id.",
                        )
                    if conf["user_id"] != user_id:
                        raise StoreError(
                            "CONFIRMATION_WRONG_USER",
                            "This confirmation_id does not belong to the authenticated user.",
                        )
                    if conf["used_at"] is not None:
                        raise StoreError(
                            "CONFIRMATION_ALREADY_USED",
                            "This confirmation_id has already been used.",
                        )
                    if _ensure_utc(conf["expires_at"]) <= now_utc:
                        raise StoreError(
                            "CONFIRMATION_EXPIRED",
                            "This confirmation_id has expired. Please call preview_order again.",
                        )
                    if conf["cart_hash"] != current_cart_hash:
                        raise StoreError(
                            "CART_CHANGED",
                            "Your cart changed after preview_order. "
                            "Please call preview_order again.",
                        )
                    if (
                        bool(conf["requires_high_value_confirm"])
                        or conf["total"] > high_value_threshold
                    ) and not confirm_high_value:
                        raise StoreError(
                            "HIGH_VALUE_CONFIRM_REQUIRED",
                            f"Order total ₹{conf['total']} exceeds ₹{high_value_threshold}. "
                            "Explicit confirmation with confirm_high_value=True is required.",
                        )

                    cur.execute(
                        "UPDATE order_confirmations SET used_at = %s WHERE confirmation_id = %s",
                        (now_utc, confirmation_id),
                    )
                    cur.execute(
                        """
                        INSERT INTO orders (
                            id, user_id, restaurant_id, confirmation_id, status, status_step,
                            delivery_address, delivery_lat, delivery_lng,
                            subtotal, delivery_fee, taxes, total, eta_minutes,
                            high_value_confirmed, placed_at
                        ) VALUES (
                            %(id)s, %(user_id)s, %(restaurant_id)s, %(confirmation_id)s,
                            %(status)s, %(status_step)s, %(delivery_address)s, %(delivery_lat)s,
                            %(delivery_lng)s, %(subtotal)s, %(delivery_fee)s, %(taxes)s,
                            %(total)s, %(eta_minutes)s, %(high_value_confirmed)s, %(placed_at)s
                        )
                        RETURNING *
                        """,
                        order_payload,
                    )
                    order_row = dict(cur.fetchone())
                    cur.executemany(
                        """
                        INSERT INTO order_items (
                            order_id, dish_id, dish_name, unit_price, quantity, line_total, notes
                        ) VALUES (
                            %(order_id)s, %(dish_id)s, %(dish_name)s,
                            %(unit_price)s, %(quantity)s, %(line_total)s, %(notes)s
                        )
                        """,
                        order_items,
                    )
                    cur.execute("DELETE FROM cart_items WHERE user_id = %s", (user_id,))
                conn.commit()
                return order_row
            except Exception:
                conn.rollback()
                raise

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM orders WHERE id = %s", (order_id,))
                row = cur.fetchone()
                return dict(row) if row else None

    def list_order_items(self, order_id: str) -> list[dict[str, Any]]:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM order_items WHERE order_id = %s ORDER BY id ASC",
                    (order_id,),
                )
                return [dict(r) for r in cur.fetchall()]

    def list_user_orders(self, user_id: str) -> list[dict[str, Any]]:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT * FROM orders WHERE user_id = %s ORDER BY placed_at DESC",
                    (user_id,),
                )
                return [dict(r) for r in cur.fetchall()]

    def update_order(self, order_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        allowed = {"status", "status_step", "cancel_reason", "cancelled_at"}
        clean = {k: v for k, v in updates.items() if k in allowed}
        if not clean:
            return self.get_order(order_id)
        set_clauses = [f"{col} = %({col})s" for col in clean]
        set_clauses.append("updated_at = NOW()")
        sql = f"UPDATE orders SET {', '.join(set_clauses)} WHERE id = %(id)s RETURNING *"
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, {**clean, "id": order_id})
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    def get_or_create_chat_session(
        self,
        user_id: str,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                if session_id:
                    cur.execute(
                        "SELECT * FROM chat_sessions WHERE id = %s AND user_id = %s",
                        (session_id, user_id),
                    )
                    existing = cur.fetchone()
                    if existing:
                        return dict(existing)
                    new_id = session_id
                else:
                    cur.execute(
                        "SELECT * FROM chat_sessions WHERE user_id = %s "
                        "ORDER BY updated_at DESC LIMIT 1",
                        (user_id,),
                    )
                    latest = cur.fetchone()
                    if latest:
                        return dict(latest)
                    new_id = f"CHT-{uuid.uuid4().hex[:12].upper()}"

                cur.execute(
                    """
                    INSERT INTO chat_sessions (id, user_id)
                    VALUES (%s, %s)
                    ON CONFLICT (id) DO NOTHING
                    RETURNING *
                    """,
                    (new_id, user_id),
                )
                row = cur.fetchone()
                if row is None:
                    cur.execute("SELECT * FROM chat_sessions WHERE id = %s", (new_id,))
                    row = cur.fetchone()
            conn.commit()
            return dict(row)

    def update_chat_session(
        self,
        session_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        allowed = {
            "title",
            "pending_confirmation_id",
            "pending_total",
            "pending_requires_high_value",
            "high_value_ack_confirmation_id",
        }
        clean = {k: v for k, v in updates.items() if k in allowed}
        if not clean:
            with connection_ctx(self._dsn) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT * FROM chat_sessions WHERE id = %s", (session_id,))
                    row = cur.fetchone()
                    return dict(row) if row else None
        set_clauses = [f"{col} = %({col})s" for col in clean]
        set_clauses.append("updated_at = NOW()")
        sql = f"UPDATE chat_sessions SET {', '.join(set_clauses)} WHERE id = %(id)s RETURNING *"
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, {**clean, "id": session_id})
                row = cur.fetchone()
            conn.commit()
            return dict(row) if row else None

    def append_chat_message(
        self,
        session_id: str,
        user_id: str,
        role: str,
        content: str,
        *,
        tool_calls: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    """
                    INSERT INTO chat_messages (
                        session_id, user_id, role, content, tool_calls, metadata
                    ) VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb)
                    RETURNING *
                    """,
                    (
                        session_id,
                        user_id,
                        role,
                        content,
                        json.dumps(tool_calls or [], ensure_ascii=False, default=str),
                        json.dumps(metadata or {}, ensure_ascii=False, default=str),
                    ),
                )
                row = cur.fetchone()
                cur.execute(
                    "UPDATE chat_sessions SET updated_at = NOW() WHERE id = %s",
                    (session_id,),
                )
            conn.commit()
            return dict(row)

    def list_chat_messages(
        self,
        user_id: str,
        session_id: str | None = None,
        *,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                if session_id:
                    cur.execute(
                        """
                        SELECT * FROM (
                            SELECT * FROM chat_messages
                            WHERE user_id = %s AND session_id = %s
                            ORDER BY id DESC
                            LIMIT %s
                        ) recent
                        ORDER BY id ASC
                        """,
                        (user_id, session_id, bounded),
                    )
                else:
                    cur.execute(
                        """
                        SELECT * FROM (
                            SELECT * FROM chat_messages
                            WHERE user_id = %s
                            ORDER BY id DESC
                            LIMIT %s
                        ) recent
                        ORDER BY id ASC
                        """,
                        (user_id, bounded),
                    )
                return [dict(r) for r in cur.fetchall()]

    def create_group_order(self, group: dict[str, Any]) -> dict[str, Any]:
        sql = """
        INSERT INTO group_orders (
            code, host_user_id, restaurant_id, status, expires_at, order_id
        ) VALUES (
            %(code)s, %(host_user_id)s, %(restaurant_id)s, %(status)s, %(expires_at)s, %(order_id)s
        )
        RETURNING *
        """
        with connection_ctx(self._dsn) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, group)
                    row = cur.fetchone()
                conn.commit()
                return dict(row)
            except Exception as exc:
                conn.rollback()
                if "unique" in str(exc).lower() or "group_orders_pkey" in str(exc):
                    raise StoreError(
                        "GROUP_CODE_EXISTS",
                        "A group order with this code already exists.",
                    ) from exc
                raise

    def get_group_order(self, code: str) -> dict[str, Any] | None:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT * FROM group_orders WHERE code = %s", (code,))
                row = cur.fetchone()
                return dict(row) if row else None

    def add_group_order_item(self, item: dict[str, Any]) -> dict[str, Any]:
        sql = """
        INSERT INTO group_order_items (
            group_code, member_name, diet, allergens, dish_id, quantity
        ) VALUES (
            %(group_code)s, %(member_name)s, %(diet)s, %(allergens)s, %(dish_id)s, %(quantity)s
        )
        RETURNING *
        """
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, item)
                row = cur.fetchone()
            conn.commit()
            return dict(row)

    def list_group_order_items(self, code: str) -> list[dict[str, Any]]:
        sql = """
        SELECT
            gi.id,
            gi.group_code,
            gi.member_name,
            gi.diet,
            gi.allergens,
            gi.dish_id,
            gi.quantity,
            gi.created_at,
            d.name AS dish_name,
            d.restaurant_id,
            d.veg_type,
            d.jain_friendly,
            d.spice_level,
            d.allergens AS dish_allergens,
            d.price AS unit_price,
            d.prep_minutes,
            d.rating AS dish_rating
        FROM group_order_items gi
        JOIN dishes d ON d.id = gi.dish_id
        WHERE gi.group_code = %s
        ORDER BY gi.id ASC
        """
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (code,))
                return [dict(r) for r in cur.fetchall()]

    def delete_group_order_item(self, code: str, item_id: int) -> bool:
        with connection_ctx(self._dsn) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "DELETE FROM group_order_items WHERE group_code = %s AND id = %s",
                    (code, int(item_id)),
                )
                deleted = cur.rowcount > 0
            conn.commit()
            return deleted

    def finalize_group_order_atomic(
        self,
        *,
        code: str,
        host_user_id: str,
        now: datetime,
        confirmation_payload: dict[str, Any],
        order_payload: dict[str, Any],
        order_items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now_utc = _ensure_utc(now)
        with connection_ctx(self._dsn) as conn:
            try:
                with conn.cursor() as cur:
                    cur.execute(
                        "SELECT * FROM group_orders WHERE code = %s FOR UPDATE",
                        (code,),
                    )
                    group = cur.fetchone()
                    if group is None:
                        raise StoreError("GROUP_NOT_FOUND", f"Group order '{code}' not found.")
                    if group["host_user_id"] != host_user_id:
                        raise StoreError(
                            "FORBIDDEN",
                            "Only the group order host can place this order.",
                        )
                    if group["status"] != "OPEN":
                        raise StoreError(
                            "GROUP_NOT_OPEN",
                            f"Group order is already '{group['status']}'.",
                        )
                    if _ensure_utc(group["expires_at"]) <= now_utc:
                        raise StoreError(
                            "GROUP_EXPIRED",
                            "This group order link has expired.",
                        )

                    cur.execute(
                        """
                        INSERT INTO order_confirmations (
                            confirmation_id, user_id, cart_hash, subtotal, delivery_fee,
                            taxes, total, eta_minutes, requires_high_value_confirm,
                            expires_at, used_at
                        ) VALUES (
                            %(confirmation_id)s, %(user_id)s, %(cart_hash)s, %(subtotal)s,
                            %(delivery_fee)s, %(taxes)s, %(total)s, %(eta_minutes)s,
                            %(requires_high_value_confirm)s, %(expires_at)s, %(used_at)s
                        )
                        """,
                        confirmation_payload,
                    )
                    cur.execute(
                        """
                        INSERT INTO orders (
                            id, user_id, restaurant_id, confirmation_id, status, status_step,
                            delivery_address, delivery_lat, delivery_lng,
                            subtotal, delivery_fee, taxes, total, eta_minutes,
                            high_value_confirmed, placed_at
                        ) VALUES (
                            %(id)s, %(user_id)s, %(restaurant_id)s, %(confirmation_id)s,
                            %(status)s, %(status_step)s, %(delivery_address)s, %(delivery_lat)s,
                            %(delivery_lng)s, %(subtotal)s, %(delivery_fee)s, %(taxes)s,
                            %(total)s, %(eta_minutes)s, %(high_value_confirmed)s, %(placed_at)s
                        )
                        RETURNING *
                        """,
                        order_payload,
                    )
                    order_row = dict(cur.fetchone())
                    cur.executemany(
                        """
                        INSERT INTO order_items (
                            order_id, dish_id, dish_name, unit_price, quantity, line_total, notes
                        ) VALUES (
                            %(order_id)s, %(dish_id)s, %(dish_name)s,
                            %(unit_price)s, %(quantity)s, %(line_total)s, %(notes)s
                        )
                        """,
                        order_items,
                    )
                    cur.execute(
                        "UPDATE group_orders SET status = 'PLACED', order_id = %s WHERE code = %s",
                        (order_row["id"], code),
                    )
                conn.commit()
                return order_row
            except Exception:
                conn.rollback()
                raise


class InMemoryStore:
    """In-memory Store implementation for fast offline unit tests."""

    def __init__(
        self,
        restaurants: list[dict[str, Any]] | None = None,
        dishes: list[dict[str, Any]] | None = None,
    ) -> None:
        self.users: dict[str, dict[str, Any]] = {}
        self.restaurants: dict[str, dict[str, Any]] = {
            r["id"]: copy.deepcopy(r) for r in (restaurants or [])
        }
        self.dishes: dict[str, dict[str, Any]] = {
            d["id"]: copy.deepcopy(d) for d in (dishes or [])
        }
        self.carts: dict[str, dict[str, dict[str, Any]]] = {}
        self.confirmations: dict[str, dict[str, Any]] = {}
        self.orders: dict[str, dict[str, Any]] = {}
        self.order_items: dict[str, list[dict[str, Any]]] = {}
        self.chat_sessions: dict[str, dict[str, Any]] = {}
        self.chat_messages: list[dict[str, Any]] = []
        self.group_orders: dict[str, dict[str, Any]] = {}
        self.group_order_items: dict[str, list[dict[str, Any]]] = {}
        self._seq = 1

    def _next_id(self) -> int:
        val = self._seq
        self._seq += 1
        return val

    def create_user(self, user: dict[str, Any]) -> dict[str, Any]:
        email = user.get("email")
        if email:
            for existing in self.users.values():
                if existing.get("email") and existing["email"].lower() == email.lower():
                    raise StoreError("EMAIL_EXISTS", "An account with this email already exists.")
        now = datetime.now(UTC)
        record = copy.deepcopy(user)
        record.setdefault("created_at", now)
        record.setdefault("updated_at", now)
        self.users[record["id"]] = record
        return copy.deepcopy(record)

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        row = self.users.get(user_id)
        return copy.deepcopy(row) if row else None

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        for row in self.users.values():
            if row.get("email") and row["email"].lower() == email.lower():
                return copy.deepcopy(row)
        return None

    def update_user(self, user_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        if user_id not in self.users:
            return None
        allowed = {"name", "diet", "allergens", "city", "address", "lat", "lng", "default_budget"}
        for key, value in updates.items():
            if key in allowed:
                self.users[user_id][key] = copy.deepcopy(value)
        self.users[user_id]["updated_at"] = datetime.now(UTC)
        return copy.deepcopy(self.users[user_id])

    def list_restaurants(
        self,
        *,
        query: str | None = None,
        city: str | None = None,
        cuisine: str | None = None,
        open_only: bool = False,
        max_price_band: int | None = None,
        min_rating: float | None = None,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        q = query.lower() if query else None
        c_filter = city.lower() if city else None
        cu_filter = cuisine.lower() if cuisine else None
        for r in self.restaurants.values():
            if c_filter and r.get("city", "").lower() != c_filter:
                continue
            if cu_filter and cu_filter not in r.get("cuisine", "").lower():
                continue
            if open_only and not r.get("is_open", False):
                continue
            if max_price_band is not None and r.get("price_band", 0) > int(max_price_band):
                continue
            if min_rating is not None and r.get("rating", 0.0) < float(min_rating):
                continue
            if q:
                haystack = (
                    f"{r.get('name', '')} {r.get('cuisine', '')} {r.get('description', '')}"
                ).lower()
                if q not in haystack:
                    continue
            results.append(copy.deepcopy(r))
        results.sort(key=lambda item: (-float(item.get("rating", 0.0)), item.get("id", "")))
        return results

    def get_restaurant(self, restaurant_id: str) -> dict[str, Any] | None:
        row = self.restaurants.get(restaurant_id)
        return copy.deepcopy(row) if row else None

    def list_dishes_for_restaurant(self, restaurant_id: str) -> list[dict[str, Any]]:
        items = [
            copy.deepcopy(d)
            for d in self.dishes.values()
            if d.get("restaurant_id") == restaurant_id
        ]
        items.sort(key=lambda item: item.get("id", ""))
        return items

    def get_dish(self, dish_id: str) -> dict[str, Any] | None:
        row = self.dishes.get(dish_id)
        return copy.deepcopy(row) if row else None

    def get_cart_items(self, user_id: str) -> list[dict[str, Any]]:
        user_cart = self.carts.get(user_id, {})
        rows: list[dict[str, Any]] = []
        for entry in sorted(user_cart.values(), key=lambda item: item["id"]):
            dish = self.dishes[entry["dish_id"]]
            rows.append(
                {
                    "id": entry["id"],
                    "user_id": user_id,
                    "dish_id": entry["dish_id"],
                    "restaurant_id": entry["restaurant_id"],
                    "quantity": entry["quantity"],
                    "notes": entry["notes"],
                    "dish_name": dish["name"],
                    "veg_type": dish["veg_type"],
                    "jain_friendly": dish["jain_friendly"],
                    "spice_level": dish["spice_level"],
                    "allergens": copy.deepcopy(dish.get("allergens", [])),
                    "unit_price": dish["price"],
                    "prep_minutes": dish["prep_minutes"],
                    "dish_rating": dish["rating"],
                }
            )
        return rows

    def upsert_cart_item(
        self,
        user_id: str,
        dish_id: str,
        restaurant_id: str,
        quantity: int,
        notes: str = "",
        *,
        add_to_existing: bool = True,
    ) -> dict[str, Any]:
        user_cart = self.carts.setdefault(user_id, {})
        if dish_id in user_cart:
            existing = user_cart[dish_id]
            existing["quantity"] = (
                existing["quantity"] + int(quantity) if add_to_existing else int(quantity)
            )
            if notes or not add_to_existing:
                existing["notes"] = notes
            return copy.deepcopy(existing)
        record = {
            "id": self._next_id(),
            "user_id": user_id,
            "dish_id": dish_id,
            "restaurant_id": restaurant_id,
            "quantity": int(quantity),
            "notes": notes,
        }
        user_cart[dish_id] = record
        return copy.deepcopy(record)

    def remove_cart_item(self, user_id: str, dish_id: str) -> bool:
        user_cart = self.carts.get(user_id)
        if not user_cart or dish_id not in user_cart:
            return False
        user_cart.pop(dish_id, None)
        if not user_cart:
            self.carts.pop(user_id, None)
        return True

    def clear_cart(self, user_id: str) -> None:
        self.carts.pop(user_id, None)

    def create_confirmation(self, confirmation: dict[str, Any]) -> dict[str, Any]:
        record = copy.deepcopy(confirmation)
        record.setdefault("used_at", None)
        record.setdefault("created_at", datetime.now(UTC))
        self.confirmations[record["confirmation_id"]] = record
        return copy.deepcopy(record)

    def get_confirmation(self, confirmation_id: str) -> dict[str, Any] | None:
        row = self.confirmations.get(confirmation_id)
        return copy.deepcopy(row) if row else None

    def finalize_order_atomic(
        self,
        *,
        confirmation_id: str,
        user_id: str,
        current_cart_hash: str,
        now: datetime,
        confirm_high_value: bool,
        order_payload: dict[str, Any],
        order_items: list[dict[str, Any]],
        high_value_threshold: int,
    ) -> dict[str, Any]:
        now_utc = _ensure_utc(now)
        conf = self.confirmations.get(confirmation_id)
        if conf is None:
            raise StoreError("CONFIRMATION_NOT_FOUND", "Invalid or unknown confirmation_id.")
        if conf["user_id"] != user_id:
            raise StoreError(
                "CONFIRMATION_WRONG_USER",
                "This confirmation_id does not belong to the authenticated user.",
            )
        if conf["used_at"] is not None:
            raise StoreError(
                "CONFIRMATION_ALREADY_USED",
                "This confirmation_id has already been used.",
            )
        if _ensure_utc(conf["expires_at"]) <= now_utc:
            raise StoreError(
                "CONFIRMATION_EXPIRED",
                "This confirmation_id has expired. Please call preview_order again.",
            )
        if conf["cart_hash"] != current_cart_hash:
            raise StoreError(
                "CART_CHANGED",
                "Your cart changed after preview_order. Please call preview_order again.",
            )
        if (
            bool(conf["requires_high_value_confirm"]) or conf["total"] > high_value_threshold
        ) and not confirm_high_value:
            raise StoreError(
                "HIGH_VALUE_CONFIRM_REQUIRED",
                f"Order total ₹{conf['total']} exceeds ₹{high_value_threshold}. "
                "Explicit confirmation with confirm_high_value=True is required.",
            )

        conf["used_at"] = now_utc
        order_record = copy.deepcopy(order_payload)
        order_record.setdefault("cancel_reason", None)
        order_record.setdefault("cancelled_at", None)
        order_record.setdefault("created_at", now_utc)
        order_record.setdefault("updated_at", now_utc)
        self.orders[order_record["id"]] = order_record
        self.order_items[order_record["id"]] = copy.deepcopy(order_items)
        self.carts.pop(user_id, None)
        return copy.deepcopy(order_record)

    def get_order(self, order_id: str) -> dict[str, Any] | None:
        row = self.orders.get(order_id)
        return copy.deepcopy(row) if row else None

    def list_order_items(self, order_id: str) -> list[dict[str, Any]]:
        return copy.deepcopy(self.order_items.get(order_id, []))

    def list_user_orders(self, user_id: str) -> list[dict[str, Any]]:
        rows = [copy.deepcopy(o) for o in self.orders.values() if o["user_id"] == user_id]
        rows.sort(key=lambda item: item["placed_at"], reverse=True)
        return rows

    def update_order(self, order_id: str, updates: dict[str, Any]) -> dict[str, Any] | None:
        if order_id not in self.orders:
            return None
        allowed = {"status", "status_step", "cancel_reason", "cancelled_at"}
        for key, value in updates.items():
            if key in allowed:
                self.orders[order_id][key] = copy.deepcopy(value)
        self.orders[order_id]["updated_at"] = datetime.now(UTC)
        return copy.deepcopy(self.orders[order_id])

    def get_or_create_chat_session(
        self,
        user_id: str,
        session_id: str | None = None,
    ) -> dict[str, Any]:
        if session_id:
            existing = self.chat_sessions.get(session_id)
            if existing and existing["user_id"] == user_id:
                return copy.deepcopy(existing)
            new_id = session_id
        else:
            user_sessions = [
                s for s in self.chat_sessions.values() if s["user_id"] == user_id
            ]
            if user_sessions:
                user_sessions.sort(key=lambda s: s["updated_at"], reverse=True)
                return copy.deepcopy(user_sessions[0])
            new_id = f"CHT-{uuid.uuid4().hex[:12].upper()}"

        now = datetime.now(UTC)
        record = {
            "id": new_id,
            "user_id": user_id,
            "title": "New order chat",
            "pending_confirmation_id": None,
            "pending_total": None,
            "pending_requires_high_value": False,
            "high_value_ack_confirmation_id": None,
            "created_at": now,
            "updated_at": now,
        }
        self.chat_sessions[new_id] = record
        return copy.deepcopy(record)

    def update_chat_session(
        self,
        session_id: str,
        updates: dict[str, Any],
    ) -> dict[str, Any] | None:
        if session_id not in self.chat_sessions:
            return None
        allowed = {
            "title",
            "pending_confirmation_id",
            "pending_total",
            "pending_requires_high_value",
            "high_value_ack_confirmation_id",
        }
        for key, value in updates.items():
            if key in allowed:
                self.chat_sessions[session_id][key] = copy.deepcopy(value)
        self.chat_sessions[session_id]["updated_at"] = datetime.now(UTC)
        return copy.deepcopy(self.chat_sessions[session_id])

    def append_chat_message(
        self,
        session_id: str,
        user_id: str,
        role: str,
        content: str,
        *,
        tool_calls: list[dict[str, Any]] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = datetime.now(UTC)
        record = {
            "id": self._next_id(),
            "session_id": session_id,
            "user_id": user_id,
            "role": role,
            "content": content,
            "tool_calls": copy.deepcopy(tool_calls or []),
            "metadata": copy.deepcopy(metadata or {}),
            "created_at": now,
        }
        self.chat_messages.append(record)
        if session_id in self.chat_sessions:
            self.chat_sessions[session_id]["updated_at"] = now
        return copy.deepcopy(record)

    def list_chat_messages(
        self,
        user_id: str,
        session_id: str | None = None,
        *,
        limit: int = 40,
    ) -> list[dict[str, Any]]:
        bounded = max(1, min(int(limit), 200))
        filtered = [
            m
            for m in self.chat_messages
            if m["user_id"] == user_id and (session_id is None or m["session_id"] == session_id)
        ]
        return [copy.deepcopy(m) for m in filtered[-bounded:]]

    def create_group_order(self, group: dict[str, Any]) -> dict[str, Any]:
        code = group["code"]
        if code in self.group_orders:
            raise StoreError("GROUP_CODE_EXISTS", "A group order with this code already exists.")
        record = copy.deepcopy(group)
        record.setdefault("status", "OPEN")
        record.setdefault("order_id", None)
        record.setdefault("created_at", datetime.now(UTC))
        self.group_orders[code] = record
        self.group_order_items.setdefault(code, [])
        return copy.deepcopy(record)

    def get_group_order(self, code: str) -> dict[str, Any] | None:
        row = self.group_orders.get(code)
        return copy.deepcopy(row) if row else None

    def add_group_order_item(self, item: dict[str, Any]) -> dict[str, Any]:
        code = item["group_code"]
        record = copy.deepcopy(item)
        record["id"] = self._next_id()
        record.setdefault("created_at", datetime.now(UTC))
        self.group_order_items.setdefault(code, []).append(record)
        return copy.deepcopy(record)

    def list_group_order_items(self, code: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for entry in self.group_order_items.get(code, []):
            dish = self.dishes[entry["dish_id"]]
            rows.append(
                {
                    "id": entry["id"],
                    "group_code": entry["group_code"],
                    "member_name": entry["member_name"],
                    "diet": entry["diet"],
                    "allergens": copy.deepcopy(entry.get("allergens") or []),
                    "dish_id": entry["dish_id"],
                    "quantity": int(entry["quantity"]),
                    "created_at": entry["created_at"],
                    "dish_name": dish["name"],
                    "restaurant_id": dish["restaurant_id"],
                    "veg_type": dish["veg_type"],
                    "jain_friendly": bool(dish["jain_friendly"]),
                    "spice_level": int(dish["spice_level"]),
                    "dish_allergens": copy.deepcopy(dish.get("allergens") or []),
                    "unit_price": int(dish["price"]),
                    "prep_minutes": int(dish["prep_minutes"]),
                    "dish_rating": float(dish["rating"]),
                }
            )
        rows.sort(key=lambda item: item["id"])
        return rows

    def delete_group_order_item(self, code: str, item_id: int) -> bool:
        items = self.group_order_items.get(code, [])
        for idx, entry in enumerate(items):
            if int(entry["id"]) == int(item_id):
                items.pop(idx)
                return True
        return False

    def finalize_group_order_atomic(
        self,
        *,
        code: str,
        host_user_id: str,
        now: datetime,
        confirmation_payload: dict[str, Any],
        order_payload: dict[str, Any],
        order_items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        now_utc = _ensure_utc(now)
        group = self.group_orders.get(code)
        if group is None:
            raise StoreError("GROUP_NOT_FOUND", f"Group order '{code}' not found.")
        if group["host_user_id"] != host_user_id:
            raise StoreError("FORBIDDEN", "Only the group order host can place this order.")
        if group["status"] != "OPEN":
            raise StoreError("GROUP_NOT_OPEN", f"Group order is already '{group['status']}'.")
        if _ensure_utc(group["expires_at"]) <= now_utc:
            raise StoreError("GROUP_EXPIRED", "This group order link has expired.")

        conf_record = copy.deepcopy(confirmation_payload)
        conf_record.setdefault("created_at", now_utc)
        self.confirmations[conf_record["confirmation_id"]] = conf_record

        order_record = copy.deepcopy(order_payload)
        order_record.setdefault("cancel_reason", None)
        order_record.setdefault("cancelled_at", None)
        order_record.setdefault("created_at", now_utc)
        order_record.setdefault("updated_at", now_utc)
        self.orders[order_record["id"]] = order_record
        self.order_items[order_record["id"]] = copy.deepcopy(order_items)

        group["status"] = "PLACED"
        group["order_id"] = order_record["id"]
        return copy.deepcopy(order_record)
