"""Deterministic Group Orders service via shared links.

Reuses the exact same guardrail checks as single-user ordering:
- Closed restaurant rejection
- Dish-belongs-to-restaurant enforcement
- Per-member diet + allergen checks
- Host-only order placement (403 for non-hosts)
- High-value (>₹2,000) double-confirm gate
- Exact rupee-level per-member split of ₹40 delivery fee + 5% tax
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from backend.commerce.service import (
    CommerceError,
    _format_order_response,
    _format_restaurant_public,
    _serialize_dt,
    compute_pricing,
    estimate_eta_minutes,
    haversine_km,
)
from backend.config import (
    DELIVERY_FEE_INR,
    HIGH_VALUE_THRESHOLD,
    TAX_RATE,
)
from backend.db.store import Store, StoreError
from backend.guardrails.checks import (
    GuardrailError,
    check_dish_allowed,
    check_high_value_gate,
    check_restaurant_open,
    get_dish_effective_allergens,
    normalize_allergens,
    normalize_diet,
    requires_high_value_confirm,
)

GROUP_ORDER_TTL_SECONDS = 7200
_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
_CODE_LENGTH = 8


def _now_utc(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    if now.tzinfo is None:
        return now.replace(tzinfo=UTC)
    return now.astimezone(UTC)


def _normalize_code(code: str) -> str:
    return (code or "").strip().upper()


def _generate_group_code() -> str:
    return "".join(secrets.choice(_CODE_ALPHABET) for _ in range(_CODE_LENGTH))


def _allocate_proportional_shares(total_amount: int, weights: list[int]) -> list[int]:
    """Split an integer rupee amount proportionally using largest-remainder rounding."""
    count = len(weights)
    if count == 0 or total_amount <= 0:
        return [0] * count
    weight_sum = sum(weights)
    if weight_sum <= 0:
        return [0] * count

    raw_shares = [(total_amount * w) / weight_sum for w in weights]
    floored = [int(s) for s in raw_shares]
    remainder = total_amount - sum(floored)

    order = sorted(
        range(count),
        key=lambda i: (raw_shares[i] - floored[i], weights[i], -i),
        reverse=True,
    )
    for idx in range(remainder):
        floored[order[idx]] += 1
    return floored


def _allocate_equal_shares(total_amount: int, count: int) -> list[int]:
    """Split an integer rupee fee evenly across members so shares sum exactly."""
    if count <= 0 or total_amount <= 0:
        return [0] * max(0, count)
    base, rem = divmod(total_amount, count)
    return [base + (1 if idx < rem else 0) for idx in range(count)]


def compute_group_pricing_and_splits(
    raw_items: list[dict[str, Any]],
) -> dict[str, Any]:
    """Group items by member and compute combined + exact per-member INR splits."""
    pricing = compute_pricing(raw_items)
    if not raw_items:
        return {
            **pricing,
            "members": [],
            "items": [],
        }

    formatted_items: list[dict[str, Any]] = []
    members_map: dict[str, dict[str, Any]] = {}
    member_order: list[str] = []

    for row in raw_items:
        qty = int(row["quantity"])
        unit_price = int(row["unit_price"])
        line_total = unit_price * qty
        member_name = str(row["member_name"]).strip()
        member_key = member_name.lower()

        effective_allergens = sorted(
            get_dish_effective_allergens(
                {
                    "veg_type": row["veg_type"],
                    "allergens": row.get("dish_allergens") or [],
                }
            )
        )
        item_obj = {
            "id": int(row["id"]),
            "member_name": member_name,
            "diet": row["diet"],
            "allergens": list(row.get("allergens") or []),
            "dish_id": row["dish_id"],
            "dish_name": row["dish_name"],
            "veg_type": row["veg_type"],
            "jain_friendly": bool(row["jain_friendly"]),
            "spice_level": int(row["spice_level"]),
            "dish_allergens": effective_allergens,
            "unit_price": unit_price,
            "quantity": qty,
            "line_total": line_total,
            "prep_minutes": int(row["prep_minutes"]),
            "created_at": _serialize_dt(row.get("created_at")),
        }
        formatted_items.append(item_obj)

        if member_key not in members_map:
            member_order.append(member_key)
            members_map[member_key] = {
                "member_name": member_name,
                "diet": row["diet"],
                "allergens": set(row.get("allergens") or []),
                "items": [],
                "subtotal": 0,
            }
        else:
            members_map[member_key]["allergens"].update(row.get("allergens") or [])
            members_map[member_key]["diet"] = row["diet"]

        members_map[member_key]["items"].append(item_obj)
        members_map[member_key]["subtotal"] += line_total

    member_count = len(member_order)
    subtotals = [members_map[k]["subtotal"] for k in member_order]
    delivery_shares = _allocate_equal_shares(pricing["delivery_fee"], member_count)
    tax_shares = _allocate_proportional_shares(pricing["taxes"], subtotals)

    members: list[dict[str, Any]] = []
    for idx, key in enumerate(member_order):
        entry = members_map[key]
        subtotal = int(entry["subtotal"])
        d_share = delivery_shares[idx]
        t_share = tax_shares[idx]
        members.append(
            {
                "member_name": entry["member_name"],
                "diet": entry["diet"],
                "allergens": sorted(entry["allergens"]),
                "items": entry["items"],
                "item_count": sum(i["quantity"] for i in entry["items"]),
                "subtotal": subtotal,
                "delivery_share": d_share,
                "tax_share": t_share,
                "total": subtotal + d_share + t_share,
            }
        )

    return {
        **pricing,
        "members": members,
        "items": formatted_items,
    }


def _compute_group_hash(code: str, raw_items: list[dict[str, Any]]) -> str:
    canonical = sorted(
        (
            int(item["id"]),
            str(item["member_name"]),
            str(item["dish_id"]),
            int(item["quantity"]),
            int(item["unit_price"]),
        )
        for item in raw_items
    )
    payload = json.dumps({"code": code, "items": canonical}, separators=(",", ":"))
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _format_menu_dish(dish: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": dish["id"],
        "restaurant_id": dish["restaurant_id"],
        "name": dish["name"],
        "veg_type": dish["veg_type"],
        "jain_friendly": bool(dish["jain_friendly"]),
        "spice_level": int(dish["spice_level"]),
        "allergens": sorted(get_dish_effective_allergens(dish)),
        "price": int(dish["price"]),
        "prep_minutes": int(dish["prep_minutes"]),
        "rating": float(dish["rating"]),
    }


def get_group_order_summary(
    store: Store,
    code: str,
    *,
    viewer_user: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Return full public group order summary with menu, grouped items, and splits."""
    norm_code = _normalize_code(code)
    group = store.get_group_order(norm_code)
    if group is None:
        raise CommerceError("GROUP_NOT_FOUND", f"Group order '{norm_code}' not found.")

    restaurant = store.get_restaurant(group["restaurant_id"])
    if restaurant is None:
        raise CommerceError(
            "RESTAURANT_NOT_FOUND",
            f"Restaurant '{group['restaurant_id']}' not found.",
        )

    now_utc = _now_utc(now)
    expires_at = group["expires_at"]
    is_expired = (
        group["status"] == "OPEN"
        and isinstance(expires_at, datetime)
        and _now_utc(expires_at) <= now_utc
    )

    dishes = store.list_dishes_for_restaurant(restaurant["id"])
    avg_prep = (
        round(sum(int(d["prep_minutes"]) for d in dishes) / len(dishes)) if dishes else 20
    )
    raw_items = store.list_group_order_items(norm_code)
    split_data = compute_group_pricing_and_splits(raw_items)

    host_user = store.get_user_by_id(group["host_user_id"])
    host_name = host_user.get("name", "Host") if host_user else "Host"
    is_host = bool(viewer_user is not None and viewer_user["id"] == group["host_user_id"])

    order_status: str | None = None
    if group.get("order_id"):
        order_row = store.get_order(group["order_id"])
        if order_row is not None:
            order_status = str(order_row["status"])

    return {
        "code": norm_code,
        "share_path": f"/group/{norm_code}",
        "status": group["status"],
        "is_expired": is_expired,
        "expires_at": _serialize_dt(expires_at),
        "created_at": _serialize_dt(group.get("created_at")),
        "order_id": group.get("order_id"),
        "order_status": order_status,
        "host_user_id": group["host_user_id"],
        "host_name": host_name,
        "is_host": is_host,
        "restaurant": _format_restaurant_public(
            restaurant,
            user=viewer_user if is_host else None,
            avg_prep_minutes=avg_prep,
        ),
        "menu": [_format_menu_dish(d) for d in dishes],
        "items": split_data["items"],
        "members": split_data["members"],
        "item_count": sum(int(i["quantity"]) for i in split_data["items"]),
        "member_count": len(split_data["members"]),
        "subtotal": split_data["subtotal"],
        "delivery_fee": split_data["delivery_fee"],
        "taxes": split_data["taxes"],
        "total": split_data["total"],
        "delivery_fee_rate": DELIVERY_FEE_INR,
        "tax_rate": TAX_RATE,
        "high_value_threshold": HIGH_VALUE_THRESHOLD,
        "requires_high_value_confirm": requires_high_value_confirm(
            split_data["total"], HIGH_VALUE_THRESHOLD
        ),
    }


def create_group_order(
    store: Store,
    host_user: dict[str, Any],
    restaurant_id: str,
    *,
    now: datetime | None = None,
    ttl_seconds: int = GROUP_ORDER_TTL_SECONDS,
) -> dict[str, Any]:
    """Create a new shareable OPEN group order for an open restaurant."""
    rest_id = (restaurant_id or "").strip()
    if not rest_id:
        raise CommerceError("RESTAURANT_REQUIRED", "restaurant_id is required.")

    restaurant = store.get_restaurant(rest_id)
    if restaurant is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", f"Restaurant '{rest_id}' not found.")

    check_restaurant_open(restaurant)

    now_utc = _now_utc(now)
    expires_at = now_utc + timedelta(seconds=ttl_seconds)

    created_code = ""
    for _ in range(8):
        candidate = _generate_group_code()
        try:
            store.create_group_order(
                {
                    "code": candidate,
                    "host_user_id": host_user["id"],
                    "restaurant_id": restaurant["id"],
                    "status": "OPEN",
                    "expires_at": expires_at,
                    "order_id": None,
                }
            )
            created_code = candidate
            break
        except StoreError as exc:
            if exc.code == "GROUP_CODE_EXISTS":
                continue
            raise

    if not created_code:
        raise CommerceError("CODE_GENERATION_FAILED", "Could not allocate a unique group code.")

    return get_group_order_summary(store, created_code, viewer_user=host_user, now=now_utc)


def add_group_order_item(
    store: Store,
    code: str,
    *,
    member_name: str,
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    dish_id: str,
    quantity: int = 1,
    viewer_user: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Add a friend's item to an OPEN group order with deterministic guardrails."""
    norm_code = _normalize_code(code)
    group = store.get_group_order(norm_code)
    if group is None:
        raise CommerceError("GROUP_NOT_FOUND", f"Group order '{norm_code}' not found.")

    now_utc = _now_utc(now)
    if group["status"] != "OPEN":
        raise CommerceError(
            "GROUP_NOT_OPEN",
            f"Cannot add items because group order is '{group['status']}'.",
        )
    if isinstance(group["expires_at"], datetime) and _now_utc(group["expires_at"]) <= now_utc:
        raise CommerceError("GROUP_EXPIRED", "This group order link has expired.")

    clean_name = (member_name or "").strip()
    if not clean_name:
        raise CommerceError("MEMBER_NAME_REQUIRED", "member_name is required.")
    if len(clean_name) > 60:
        raise CommerceError("MEMBER_NAME_TOO_LONG", "member_name must be 60 characters or fewer.")
    if int(quantity) <= 0:
        raise CommerceError("INVALID_QUANTITY", "Quantity must be a positive integer.")

    norm_diet = normalize_diet(diet or "nonveg")
    norm_allergens = normalize_allergens(allergens or [])

    restaurant = store.get_restaurant(group["restaurant_id"])
    if restaurant is None:
        raise CommerceError(
            "RESTAURANT_NOT_FOUND",
            f"Restaurant '{group['restaurant_id']}' not found.",
        )
    check_restaurant_open(restaurant)

    clean_dish_id = (dish_id or "").strip()
    dish = store.get_dish(clean_dish_id)
    if dish is None:
        raise CommerceError("DISH_NOT_FOUND", f"Dish '{clean_dish_id}' not found.")

    if dish["restaurant_id"] != restaurant["id"]:
        raise GuardrailError(
            code="WRONG_RESTAURANT",
            message=(
                f"Dish '{dish['name']}' ({dish['id']}) does not belong to "
                f"'{restaurant['name']}' ({restaurant['id']})."
            ),
            details={
                "dish_id": dish["id"],
                "dish_restaurant_id": dish["restaurant_id"],
                "group_restaurant_id": restaurant["id"],
            },
        )

    # Enforce open restaurant + friend's diet + friend's allergen checks
    check_dish_allowed(
        dish=dish,
        restaurant=restaurant,
        diet=norm_diet,
        user_allergens=norm_allergens,
    )

    store.add_group_order_item(
        {
            "group_code": norm_code,
            "member_name": clean_name,
            "diet": norm_diet,
            "allergens": norm_allergens,
            "dish_id": dish["id"],
            "quantity": int(quantity),
        }
    )
    return get_group_order_summary(store, norm_code, viewer_user=viewer_user, now=now_utc)


def remove_group_order_item(
    store: Store,
    code: str,
    item_id: int,
    *,
    viewer_user: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Remove an item from an OPEN group order."""
    norm_code = _normalize_code(code)
    group = store.get_group_order(norm_code)
    if group is None:
        raise CommerceError("GROUP_NOT_FOUND", f"Group order '{norm_code}' not found.")

    now_utc = _now_utc(now)
    if group["status"] != "OPEN":
        raise CommerceError(
            "GROUP_NOT_OPEN",
            f"Cannot remove items because group order is '{group['status']}'.",
        )
    if isinstance(group["expires_at"], datetime) and _now_utc(group["expires_at"]) <= now_utc:
        raise CommerceError("GROUP_EXPIRED", "This group order link has expired.")

    deleted = store.delete_group_order_item(norm_code, int(item_id))
    if not deleted:
        raise CommerceError(
            "GROUP_ITEM_NOT_FOUND",
            f"Item {item_id} was not found in group order '{norm_code}'.",
        )
    return get_group_order_summary(store, norm_code, viewer_user=viewer_user, now=now_utc)


def place_group_order(
    store: Store,
    host_user: dict[str, Any],
    code: str,
    *,
    confirm_high_value: bool = False,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Host-only placement of a group order into real `orders` and `order_items`."""
    norm_code = _normalize_code(code)
    group = store.get_group_order(norm_code)
    if group is None:
        raise CommerceError("GROUP_NOT_FOUND", f"Group order '{norm_code}' not found.")

    if group["host_user_id"] != host_user["id"]:
        raise CommerceError(
            "FORBIDDEN",
            "Only the group order host can place this order.",
        )

    now_utc = _now_utc(now)
    if group["status"] != "OPEN":
        raise CommerceError(
            "GROUP_NOT_OPEN",
            f"Group order is already '{group['status']}'.",
        )
    if isinstance(group["expires_at"], datetime) and _now_utc(group["expires_at"]) <= now_utc:
        raise CommerceError("GROUP_EXPIRED", "This group order link has expired.")

    restaurant = store.get_restaurant(group["restaurant_id"])
    if restaurant is None:
        raise CommerceError(
            "RESTAURANT_NOT_FOUND",
            f"Restaurant '{group['restaurant_id']}' not found.",
        )
    check_restaurant_open(restaurant)

    raw_items = store.list_group_order_items(norm_code)
    if not raw_items:
        raise CommerceError("GROUP_EMPTY", "Add at least one item before placing the group order.")

    # Re-verify every dish & member guardrail at placement time
    for row in raw_items:
        if row["restaurant_id"] != restaurant["id"]:
            raise GuardrailError(
                code="WRONG_RESTAURANT",
                message=(
                    f"Dish '{row['dish_name']}' does not belong to '{restaurant['name']}'."
                ),
                details={"dish_id": row["dish_id"], "group_restaurant_id": restaurant["id"]},
            )
        check_dish_allowed(
            dish={
                "id": row["dish_id"],
                "name": row["dish_name"],
                "veg_type": row["veg_type"],
                "jain_friendly": row["jain_friendly"],
                "allergens": row.get("dish_allergens") or [],
            },
            restaurant=restaurant,
            diet=row["diet"],
            user_allergens=row.get("allergens") or [],
        )

    pricing = compute_pricing(raw_items)
    high_value = requires_high_value_confirm(pricing["total"], HIGH_VALUE_THRESHOLD)
    check_high_value_gate(
        pricing["total"],
        confirm_high_value=bool(confirm_high_value),
        threshold=HIGH_VALUE_THRESHOLD,
    )

    max_prep = max(int(row["prep_minutes"]) for row in raw_items)
    eta_min, dist_km = estimate_eta_minutes(
        max_prep,
        float(restaurant["lat"]),
        float(restaurant["lng"]),
        float(host_user["lat"]),
        float(host_user["lng"]),
    )
    if dist_km is None:
        dist_km = haversine_km(
            float(restaurant["lat"]),
            float(restaurant["lng"]),
            float(host_user["lat"]),
            float(host_user["lng"]),
        )

    confirmation_id = f"GRPCFM-{uuid.uuid4().hex[:12].upper()}"
    order_id = f"ORD-{uuid.uuid4().hex[:12].upper()}"
    cart_hash = _compute_group_hash(norm_code, raw_items)

    confirmation_payload = {
        "confirmation_id": confirmation_id,
        "user_id": host_user["id"],
        "cart_hash": cart_hash,
        "subtotal": pricing["subtotal"],
        "delivery_fee": pricing["delivery_fee"],
        "taxes": pricing["taxes"],
        "total": pricing["total"],
        "eta_minutes": eta_min,
        "requires_high_value_confirm": high_value,
        "expires_at": now_utc + timedelta(minutes=10),
        "used_at": now_utc,
    }
    order_payload = {
        "id": order_id,
        "user_id": host_user["id"],
        "restaurant_id": restaurant["id"],
        "confirmation_id": confirmation_id,
        "status": "PLACED",
        "status_step": 0,
        "delivery_address": host_user["address"],
        "delivery_lat": float(host_user["lat"]),
        "delivery_lng": float(host_user["lng"]),
        "subtotal": pricing["subtotal"],
        "delivery_fee": pricing["delivery_fee"],
        "taxes": pricing["taxes"],
        "total": pricing["total"],
        "eta_minutes": eta_min,
        "high_value_confirmed": bool(high_value and confirm_high_value),
        "placed_at": now_utc,
    }
    order_items = [
        {
            "order_id": order_id,
            "dish_id": row["dish_id"],
            "dish_name": row["dish_name"],
            "unit_price": int(row["unit_price"]),
            "quantity": int(row["quantity"]),
            "line_total": int(row["unit_price"]) * int(row["quantity"]),
            "notes": f"Group {norm_code} — {row['member_name']}",
        }
        for row in raw_items
    ]

    try:
        created_order = store.finalize_group_order_atomic(
            code=norm_code,
            host_user_id=host_user["id"],
            now=now_utc,
            confirmation_payload=confirmation_payload,
            order_payload=order_payload,
            order_items=order_items,
        )
    except StoreError as exc:
        raise CommerceError(exc.code, exc.message) from exc

    return {
        "group": get_group_order_summary(store, norm_code, viewer_user=host_user, now=now_utc),
        "order": _format_order_response(
            created_order,
            order_items,
            restaurant,
            distance_km=dist_km,
        ),
    }
