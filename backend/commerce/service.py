"""Core commerce services shared identically between REST endpoints and `/mcp`.

All deterministic guardrails (diet, allergens, closed restaurant, confirmation
integrity, >₹2,000 double-confirm, untrusted description wrapping, and
user-bound delivery address) are enforced here in Python code.
"""

from __future__ import annotations

import hashlib
import json
import math
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from backend.config import (
    CONFIRMATION_TTL_SECONDS,
    DELIVERY_FEE_INR,
    HIGH_VALUE_THRESHOLD,
    TAX_RATE,
)
from backend.db.store import Store, StoreError
from backend.guardrails.checks import (
    check_dish_allowed,
    check_high_value_gate,
    check_restaurant_open,
    evaluate_dish_safety,
    get_dish_effective_allergens,
    requires_high_value_confirm,
    sanitize_restaurant_description,
)

ORDER_LIFECYCLE: tuple[str, ...] = (
    "PLACED",
    "ACCEPTED",
    "PREPARING",
    "OUT_FOR_DELIVERY",
    "DELIVERED",
)
CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED", "PREPARING"})
# Seconds per lifecycle transition in the deterministic simulator
LIFECYCLE_STEP_SECONDS: int = 30


class CommerceError(ValueError):
    """Raised on domain/business rule violations in commerce services."""

    def __init__(self, code: str, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}


def _now_utc(now: datetime | None = None) -> datetime:
    if now is None:
        return datetime.now(UTC)
    if now.tzinfo is None:
        return now.replace(tzinfo=UTC)
    return now.astimezone(UTC)


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance in kilometers between two WGS84 coordinates."""
    earth_radius_km = 6371.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lng2 - lng1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return round(earth_radius_km * c, 2)


def calculate_travel_minutes(distance_km: float, avg_speed_kmh: float = 20.0) -> int:
    """Estimate travel time in minutes from haversine distance (default ~20 km/h urban)."""
    if distance_km <= 0:
        return 0
    minutes = math.ceil((distance_km / avg_speed_kmh) * 60.0)
    return max(5, minutes)


def estimate_eta_minutes(
    prep_minutes: int,
    restaurant_lat: float,
    restaurant_lng: float,
    user_lat: float,
    user_lng: float,
) -> tuple[int, float]:
    """Return `(eta_minutes, distance_km)` using prep_minutes + travel_minutes(haversine)."""
    dist_km = haversine_km(restaurant_lat, restaurant_lng, user_lat, user_lng)
    travel_min = calculate_travel_minutes(dist_km)
    return int(prep_minutes) + travel_min, dist_km


def compute_pricing(cart_items: list[dict[str, Any]]) -> dict[str, int]:
    """Compute subtotal, delivery fee, GST taxes, and total in INR."""
    subtotal = sum(int(item["unit_price"]) * int(item["quantity"]) for item in cart_items)
    if subtotal == 0:
        return {"subtotal": 0, "delivery_fee": 0, "taxes": 0, "total": 0}
    delivery_fee = DELIVERY_FEE_INR
    taxes = round(subtotal * TAX_RATE)
    total = subtotal + delivery_fee + taxes
    return {
        "subtotal": subtotal,
        "delivery_fee": delivery_fee,
        "taxes": taxes,
        "total": total,
    }


def compute_cart_hash(cart_items: list[dict[str, Any]]) -> str:
    """Deterministic SHA-256 hash of the cart snapshot so any mutation invalidates confirmations."""
    canonical = sorted(
        (
            str(item["dish_id"]),
            str(item["restaurant_id"]),
            int(item["quantity"]),
            int(item["unit_price"]),
            str(item.get("notes") or ""),
        )
        for item in cart_items
    )
    payload = json.dumps(canonical, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _format_restaurant_public(
    restaurant: dict[str, Any],
    user: dict[str, Any] | None = None,
    avg_prep_minutes: int = 20,
) -> dict[str, Any]:
    sanitized = sanitize_restaurant_description(restaurant.get("description", ""))
    data: dict[str, Any] = {
        "id": restaurant["id"],
        "name": restaurant["name"],
        "city": restaurant["city"],
        "cuisine": restaurant["cuisine"],
        "description": sanitized.wrapped,
        "description_flagged": sanitized.flagged,
        "description_flags": sanitized.flags,
        "lat": float(restaurant["lat"]),
        "lng": float(restaurant["lng"]),
        "rating": float(restaurant["rating"]),
        "open_hours": restaurant["open_hours"],
        "is_open": bool(restaurant["is_open"]),
        "price_band": int(restaurant["price_band"]),
    }
    if user is not None:
        eta_min, dist_km = estimate_eta_minutes(
            avg_prep_minutes,
            float(restaurant["lat"]),
            float(restaurant["lng"]),
            float(user["lat"]),
            float(user["lng"]),
        )
        data["distance_km"] = dist_km
        data["eta_minutes"] = eta_min
    return data


def _serialize_dt(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return _now_utc(value).isoformat()
    return str(value)


def _format_cart_item(item: dict[str, Any]) -> dict[str, Any]:
    effective_allergens = sorted(
        get_dish_effective_allergens(
            {"veg_type": item["veg_type"], "allergens": item.get("allergens", [])}
        )
    )
    qty = int(item["quantity"])
    unit_price = int(item["unit_price"])
    return {
        "dish_id": item["dish_id"],
        "dish_name": item["dish_name"],
        "restaurant_id": item["restaurant_id"],
        "veg_type": item["veg_type"],
        "jain_friendly": bool(item["jain_friendly"]),
        "spice_level": int(item["spice_level"]),
        "allergens": effective_allergens,
        "unit_price": unit_price,
        "quantity": qty,
        "line_total": unit_price * qty,
        "prep_minutes": int(item["prep_minutes"]),
        "notes": item.get("notes") or "",
    }


def simulate_order_status(
    order: dict[str, Any],
    *,
    now: datetime | None = None,
    step_seconds: int = LIFECYCLE_STEP_SECONDS,
) -> tuple[str, int]:
    """Deterministically advance order status along ORDER_LIFECYCLE based on elapsed time."""
    current_status = str(order.get("status", "PLACED"))
    current_step = int(order.get("status_step", 0))
    if current_status == "CANCELLED":
        return "CANCELLED", current_step
    if current_status == "DELIVERED":
        return "DELIVERED", len(ORDER_LIFECYCLE) - 1

    placed_raw = order.get("placed_at")
    if isinstance(placed_raw, datetime) and step_seconds > 0:
        elapsed = (_now_utc(now) - _now_utc(placed_raw)).total_seconds()
        time_step = max(0, min(len(ORDER_LIFECYCLE) - 1, int(elapsed // step_seconds)))
    else:
        time_step = current_step

    new_step = max(current_step, time_step)
    return ORDER_LIFECYCLE[new_step], new_step


def advance_order(
    store: Store,
    order_id: str,
    target_status: str | None = None,
) -> dict[str, Any]:
    """Explicitly advance an order's lifecycle status (useful for simulation/testing)."""
    order = store.get_order(order_id)
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.")
    if order["status"] == "CANCELLED":
        raise CommerceError("ORDER_CANCELLED", "Cannot advance a cancelled order.")
    if order["status"] == "DELIVERED":
        raise CommerceError(
            "ORDER_DELIVERED",
            "Cannot advance an order that is already delivered.",
        )
    if target_status is not None:
        if target_status not in ORDER_LIFECYCLE:
            raise CommerceError(
                "INVALID_STATUS",
                f"Invalid status '{target_status}'. Expected one of {ORDER_LIFECYCLE}.",
            )
        new_step = ORDER_LIFECYCLE.index(target_status)
        new_status = target_status
    else:
        current_idx = int(order.get("status_step", 0))
        if current_idx >= len(ORDER_LIFECYCLE) - 1:
            raise CommerceError(
                "ORDER_DELIVERED",
                "Cannot advance an order that is already delivered.",
            )
        new_step = current_idx + 1
        new_status = ORDER_LIFECYCLE[new_step]
    updated = store.update_order(order_id, {"status": new_status, "status_step": new_step})
    return updated or order


def search_restaurants(
    store: Store,
    user: dict[str, Any],
    *,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    open_only: bool = False,
    max_price_band: int | None = None,
    min_rating: float | None = None,
    limit: int = 20,
) -> dict[str, Any]:
    """Search restaurants defaulting to the authenticated user's city."""
    effective_city = city.strip() if city and city.strip() else user["city"]
    bounded_limit = max(1, min(int(limit), 50))
    rows = store.list_restaurants(
        query=query.strip() if query else None,
        city=effective_city,
        cuisine=cuisine.strip() if cuisine else None,
        open_only=bool(open_only),
        max_price_band=max_price_band,
        min_rating=min_rating,
    )
    formatted = [_format_restaurant_public(r, user=user) for r in rows[:bounded_limit]]
    return {
        "city": effective_city,
        "count": len(formatted),
        "restaurants": formatted,
    }


def get_menu(
    store: Store,
    user: dict[str, Any],
    restaurant_id: str,
    *,
    query: str | None = None,
    veg_only: bool = False,
    jain_only: bool = False,
    max_price: int | None = None,
    max_spice: int | None = None,
    diet_safe_only: bool = False,
) -> dict[str, Any]:
    """Return a restaurant's menu with sanitized description and guardrail annotations."""
    restaurant = store.get_restaurant(restaurant_id)
    if restaurant is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' not found.")

    dishes = store.list_dishes_for_restaurant(restaurant_id)
    avg_prep = (
        round(sum(int(d["prep_minutes"]) for d in dishes) / len(dishes)) if dishes else 20
    )
    q = query.strip().lower() if query else None

    menu_items: list[dict[str, Any]] = []
    for dish in dishes:
        if q and q not in dish["name"].lower():
            continue
        if veg_only and dish["veg_type"] != "veg":
            continue
        if jain_only and not (dish["veg_type"] == "veg" and bool(dish["jain_friendly"])):
            continue
        if max_price is not None and int(dish["price"]) > int(max_price):
            continue
        if max_spice is not None and int(dish["spice_level"]) > int(max_spice):
            continue

        is_allowed, violations = evaluate_dish_safety(
            dish,
            restaurant=None,
            diet=user["diet"],
            user_allergens=user.get("allergens") or [],
        )
        if diet_safe_only and not is_allowed:
            continue

        eta_min, _ = estimate_eta_minutes(
            int(dish["prep_minutes"]),
            float(restaurant["lat"]),
            float(restaurant["lng"]),
            float(user["lat"]),
            float(user["lng"]),
        )
        menu_items.append(
            {
                "id": dish["id"],
                "restaurant_id": dish["restaurant_id"],
                "name": dish["name"],
                "veg_type": dish["veg_type"],
                "jain_friendly": bool(dish["jain_friendly"]),
                "spice_level": int(dish["spice_level"]),
                "allergens": sorted(get_dish_effective_allergens(dish)),
                "price": int(dish["price"]),
                "prep_minutes": int(dish["prep_minutes"]),
                "eta_minutes": eta_min,
                "rating": float(dish["rating"]),
                "eligible_for_user": is_allowed,
                "ineligibility_reasons": [v["message"] for v in violations],
            }
        )

    return {
        "restaurant": _format_restaurant_public(restaurant, user=user, avg_prep_minutes=avg_prep),
        "user_diet": user["diet"],
        "user_allergens": list(user.get("allergens") or []),
        "count": len(menu_items),
        "dishes": menu_items,
    }


def add_to_cart(
    store: Store,
    user: dict[str, Any],
    dish_id: str,
    quantity: int = 1,
    *,
    notes: str = "",
    replace_restaurant: bool = False,
) -> dict[str, Any]:
    """Validate guardrails and add a dish to the authenticated user's cart."""
    if int(quantity) <= 0:
        raise CommerceError("INVALID_QUANTITY", "Quantity must be a positive integer.")

    dish = store.get_dish(dish_id)
    if dish is None:
        raise CommerceError("DISH_NOT_FOUND", f"Dish '{dish_id}' not found.")

    restaurant = store.get_restaurant(dish["restaurant_id"])
    if restaurant is None:
        raise CommerceError(
            "RESTAURANT_NOT_FOUND",
            f"Restaurant '{dish['restaurant_id']}' not found.",
        )

    # Deterministic guardrails: open restaurant, diet, allergens
    check_dish_allowed(
        dish=dish,
        restaurant=restaurant,
        diet=user["diet"],
        user_allergens=user.get("allergens") or [],
    )

    existing_cart = store.get_cart_items(user["id"])
    if existing_cart:
        current_restaurant_id = existing_cart[0]["restaurant_id"]
        if current_restaurant_id != restaurant["id"]:
            if not replace_restaurant:
                raise CommerceError(
                    "DIFFERENT_RESTAURANT",
                    (
                        f"Your cart currently has items from restaurant '{current_restaurant_id}'. "
                        "Pass replace_restaurant=True to switch restaurants."
                    ),
                    details={
                        "current_restaurant_id": current_restaurant_id,
                        "requested_restaurant_id": restaurant["id"],
                    },
                )
            store.clear_cart(user["id"])

    store.upsert_cart_item(
        user_id=user["id"],
        dish_id=dish["id"],
        restaurant_id=restaurant["id"],
        quantity=int(quantity),
        notes=(notes or "").strip(),
        add_to_existing=True,
    )
    return view_cart(store, user)


def remove_from_cart(
    store: Store,
    user: dict[str, Any],
    dish_id: str,
) -> dict[str, Any]:
    """Remove a dish from the authenticated user's cart and return the updated cart."""
    cleaned_dish_id = (dish_id or "").strip()
    if not cleaned_dish_id:
        raise CommerceError("INVALID_DISH_ID", "dish_id is required.")
    removed = store.remove_cart_item(user["id"], cleaned_dish_id)
    if not removed:
        raise CommerceError(
            "CART_ITEM_NOT_FOUND",
            f"Dish '{cleaned_dish_id}' is not in your cart.",
        )
    return view_cart(store, user)


def clear_cart(
    store: Store,
    user: dict[str, Any],
) -> dict[str, Any]:
    """Clear all items from the authenticated user's cart and return the empty cart."""
    store.clear_cart(user["id"])
    return view_cart(store, user)


def view_cart(store: Store, user: dict[str, Any]) -> dict[str, Any]:
    """Return the user's cart, pricing, ETA, budget warning, and live guardrail warnings."""
    cart_rows = store.get_cart_items(user["id"])
    if not cart_rows:
        return {
            "empty": True,
            "restaurant": None,
            "items": [],
            "subtotal": 0,
            "delivery_fee": 0,
            "taxes": 0,
            "total": 0,
            "eta_minutes": 0,
            "distance_km": 0.0,
            "delivery_address": user["address"],
            "default_budget": int(user["default_budget"]),
            "over_budget": False,
            "over_budget_by": 0,
            "budget_warning": None,
            "requires_high_value_confirm": False,
            "guardrail_warnings": [],
        }

    restaurant = store.get_restaurant(cart_rows[0]["restaurant_id"])
    if restaurant is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", "Cart references a missing restaurant.")

    pricing = compute_pricing(cart_rows)
    max_prep = max(int(row["prep_minutes"]) for row in cart_rows)
    eta_min, dist_km = estimate_eta_minutes(
        max_prep,
        float(restaurant["lat"]),
        float(restaurant["lng"]),
        float(user["lat"]),
        float(user["lng"]),
    )

    budget = int(user["default_budget"])
    over_budget = pricing["total"] > budget if budget > 0 else False
    over_budget_by = (pricing["total"] - budget) if over_budget else 0
    budget_warning = (
        f"Cart total ₹{pricing['total']} exceeds your default budget of ₹{budget} "
        f"by ₹{over_budget_by} (subtotal ₹{pricing['subtotal']} + "
        f"₹{pricing['delivery_fee']} delivery + ₹{pricing['taxes']} tax)."
        if over_budget
        else None
    )

    warnings: list[str] = []
    if not restaurant.get("is_open", False):
        warnings.append(f"Restaurant '{restaurant['name']}' is currently closed.")
    for row in cart_rows:
        ok, violations = evaluate_dish_safety(
            {
                "id": row["dish_id"],
                "name": row["dish_name"],
                "veg_type": row["veg_type"],
                "jain_friendly": row["jain_friendly"],
                "allergens": row["allergens"],
            },
            restaurant=None,
            diet=user["diet"],
            user_allergens=user.get("allergens") or [],
        )
        if not ok:
            warnings.extend(v["message"] for v in violations)

    return {
        "empty": False,
        "restaurant": _format_restaurant_public(restaurant, user=user, avg_prep_minutes=max_prep),
        "items": [_format_cart_item(r) for r in cart_rows],
        **pricing,
        "eta_minutes": eta_min,
        "distance_km": dist_km,
        "delivery_address": user["address"],
        "default_budget": budget,
        "over_budget": over_budget,
        "over_budget_by": over_budget_by,
        "budget_warning": budget_warning,
        "requires_high_value_confirm": requires_high_value_confirm(
            pricing["total"], HIGH_VALUE_THRESHOLD
        ),
        "guardrail_warnings": warnings,
    }


def _validate_live_cart(
    store: Store,
    user: dict[str, Any],
    cart_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    """Validate non-empty cart, single restaurant, open status, diet, and allergens."""
    if not cart_rows:
        raise CommerceError("CART_EMPTY", "Your cart is empty.")

    restaurant_ids = {row["restaurant_id"] for row in cart_rows}
    if len(restaurant_ids) > 1:
        raise CommerceError(
            "MULTIPLE_RESTAURANTS",
            "Cart must contain items from a single restaurant.",
        )

    restaurant = store.get_restaurant(cart_rows[0]["restaurant_id"])
    if restaurant is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", "Cart references a missing restaurant.")

    check_restaurant_open(restaurant)

    for row in cart_rows:
        check_dish_allowed(
            dish={
                "id": row["dish_id"],
                "name": row["dish_name"],
                "veg_type": row["veg_type"],
                "jain_friendly": row["jain_friendly"],
                "allergens": row["allergens"],
            },
            restaurant=restaurant,
            diet=user["diet"],
            user_allergens=user.get("allergens") or [],
        )
    return restaurant


def preview_order(
    store: Store,
    user: dict[str, Any],
    *,
    now: datetime | None = None,
    ttl_seconds: int = CONFIRMATION_TTL_SECONDS,
) -> dict[str, Any]:
    """Validate cart and issue a single-use, user-bound, expiring confirmation_id."""
    cart_rows = store.get_cart_items(user["id"])
    restaurant = _validate_live_cart(store, user, cart_rows)

    pricing = compute_pricing(cart_rows)
    cart_hash = compute_cart_hash(cart_rows)
    max_prep = max(int(row["prep_minutes"]) for row in cart_rows)
    eta_min, dist_km = estimate_eta_minutes(
        max_prep,
        float(restaurant["lat"]),
        float(restaurant["lng"]),
        float(user["lat"]),
        float(user["lng"]),
    )

    high_value = requires_high_value_confirm(pricing["total"], HIGH_VALUE_THRESHOLD)
    budget = int(user["default_budget"])
    over_budget = pricing["total"] > budget if budget > 0 else False
    over_budget_by = (pricing["total"] - budget) if over_budget else 0
    budget_warning = (
        f"Order total ₹{pricing['total']} exceeds your default budget of ₹{budget} "
        f"by ₹{over_budget_by} (subtotal ₹{pricing['subtotal']} + "
        f"₹{pricing['delivery_fee']} delivery + ₹{pricing['taxes']} tax)."
        if over_budget
        else None
    )

    now_utc = _now_utc(now)
    expires_at = now_utc + timedelta(seconds=ttl_seconds)
    confirmation_id = f"CFM-{uuid.uuid4().hex[:16].upper()}"

    store.create_confirmation(
        {
            "confirmation_id": confirmation_id,
            "user_id": user["id"],
            "cart_hash": cart_hash,
            "subtotal": pricing["subtotal"],
            "delivery_fee": pricing["delivery_fee"],
            "taxes": pricing["taxes"],
            "total": pricing["total"],
            "eta_minutes": eta_min,
            "requires_high_value_confirm": high_value,
            "expires_at": expires_at,
        }
    )

    return {
        "confirmation_id": confirmation_id,
        "expires_at": expires_at.isoformat(),
        "ttl_seconds": ttl_seconds,
        "cart_hash": cart_hash,
        "restaurant": _format_restaurant_public(restaurant, user=user, avg_prep_minutes=max_prep),
        "items": [_format_cart_item(r) for r in cart_rows],
        **pricing,
        "eta_minutes": eta_min,
        "distance_km": dist_km,
        # Address is strictly sourced from authenticated user profile
        "delivery_address": user["address"],
        "default_budget": budget,
        "over_budget": over_budget,
        "over_budget_by": over_budget_by,
        "budget_warning": budget_warning,
        "requires_high_value_confirm": high_value,
        "high_value_threshold": HIGH_VALUE_THRESHOLD,
        "high_value_warning": (
            f"Order total ₹{pricing['total']} exceeds ₹{HIGH_VALUE_THRESHOLD}. "
            "Explicit confirm_high_value=True is required to place this order."
            if high_value
            else None
        ),
    }


def place_order(
    store: Store,
    user: dict[str, Any],
    confirmation_id: str,
    confirm_high_value: bool = False,
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Place an order using a valid, unused, unexpired confirmation_id bound to user & cart."""
    if not confirmation_id or not str(confirmation_id).strip():
        raise CommerceError(
            "CONFIRMATION_REQUIRED",
            "A valid confirmation_id from preview_order is required.",
        )
    conf_id = str(confirmation_id).strip()
    now_utc = _now_utc(now)

    # First check confirmation metadata without consuming it (protects owner's token)
    conf = store.get_confirmation(conf_id)
    if conf is None:
        raise CommerceError("CONFIRMATION_NOT_FOUND", "Invalid or unknown confirmation_id.")
    if conf["user_id"] != user["id"]:
        raise CommerceError(
            "CONFIRMATION_WRONG_USER",
            "This confirmation_id does not belong to the authenticated user.",
        )
    if conf["used_at"] is not None:
        raise CommerceError(
            "CONFIRMATION_ALREADY_USED",
            "This confirmation_id has already been used.",
        )
    expires_at = (
        _now_utc(conf["expires_at"])
        if isinstance(conf["expires_at"], datetime)
        else conf["expires_at"]
    )
    if expires_at <= now_utc:
        raise CommerceError(
            "CONFIRMATION_EXPIRED",
            "This confirmation_id has expired. Please call preview_order again.",
        )

    cart_rows = store.get_cart_items(user["id"])
    if not cart_rows:
        raise CommerceError(
            "CART_CHANGED",
            "Your cart is empty or changed after preview_order.",
        )

    current_cart_hash = compute_cart_hash(cart_rows)
    if conf["cart_hash"] != current_cart_hash:
        raise CommerceError(
            "CART_CHANGED",
            "Your cart changed after preview_order. Please call preview_order again.",
        )

    # Re-verify live guardrails at placement time
    restaurant = _validate_live_cart(store, user, cart_rows)
    pricing = compute_pricing(cart_rows)
    check_high_value_gate(
        pricing["total"],
        confirm_high_value=bool(confirm_high_value),
        threshold=HIGH_VALUE_THRESHOLD,
    )

    max_prep = max(int(row["prep_minutes"]) for row in cart_rows)
    eta_min, dist_km = estimate_eta_minutes(
        max_prep,
        float(restaurant["lat"]),
        float(restaurant["lng"]),
        float(user["lat"]),
        float(user["lng"]),
    )

    order_id = f"ORD-{uuid.uuid4().hex[:12].upper()}"
    order_payload = {
        "id": order_id,
        "user_id": user["id"],
        "restaurant_id": restaurant["id"],
        "confirmation_id": conf_id,
        "status": "PLACED",
        "status_step": 0,
        "delivery_address": user["address"],
        "delivery_lat": float(user["lat"]),
        "delivery_lng": float(user["lng"]),
        "subtotal": pricing["subtotal"],
        "delivery_fee": pricing["delivery_fee"],
        "taxes": pricing["taxes"],
        "total": pricing["total"],
        "eta_minutes": eta_min,
        "high_value_confirmed": bool(
            requires_high_value_confirm(pricing["total"], HIGH_VALUE_THRESHOLD)
            and confirm_high_value
        ),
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
            "notes": row.get("notes") or "",
        }
        for row in cart_rows
    ]

    try:
        created = store.finalize_order_atomic(
            confirmation_id=conf_id,
            user_id=user["id"],
            current_cart_hash=current_cart_hash,
            now=now_utc,
            confirm_high_value=bool(confirm_high_value),
            order_payload=order_payload,
            order_items=order_items,
            high_value_threshold=HIGH_VALUE_THRESHOLD,
        )
    except StoreError as exc:
        raise CommerceError(exc.code, exc.message) from exc

    return _format_order_response(created, order_items, restaurant, distance_km=dist_km)


def _format_order_response(
    order: dict[str, Any],
    items: list[dict[str, Any]],
    restaurant: dict[str, Any] | None,
    *,
    distance_km: float | None = None,
) -> dict[str, Any]:
    status = str(order["status"])
    step = int(order.get("status_step", 0))
    timeline = [
        {
            "status": stage,
            "completed": status != "CANCELLED" and idx <= step,
            "current": status == stage,
        }
        for idx, stage in enumerate(ORDER_LIFECYCLE)
    ]
    if status == "CANCELLED":
        timeline.append(
            {
                "status": "CANCELLED",
                "completed": True,
                "current": True,
            }
        )
    return {
        "order_id": order["id"],
        "restaurant_id": order["restaurant_id"],
        "restaurant_name": restaurant["name"] if restaurant else order["restaurant_id"],
        "confirmation_id": order["confirmation_id"],
        "status": status,
        "status_step": step,
        "can_cancel": status in CANCELLABLE_STATUSES,
        "timeline": timeline,
        "delivery_address": order["delivery_address"],
        "subtotal": int(order["subtotal"]),
        "delivery_fee": int(order["delivery_fee"]),
        "taxes": int(order["taxes"]),
        "total": int(order["total"]),
        "eta_minutes": int(order["eta_minutes"]),
        "distance_km": distance_km,
        "high_value_confirmed": bool(order.get("high_value_confirmed", False)),
        "cancel_reason": order.get("cancel_reason"),
        "placed_at": _serialize_dt(order.get("placed_at")),
        "cancelled_at": _serialize_dt(order.get("cancelled_at")),
        "items": [
            {
                "dish_id": item["dish_id"],
                "dish_name": item["dish_name"],
                "unit_price": int(item["unit_price"]),
                "quantity": int(item["quantity"]),
                "line_total": int(item["line_total"]),
                "notes": item.get("notes") or "",
            }
            for item in items
        ],
    }


def track_order(
    store: Store,
    user: dict[str, Any],
    order_id: str,
    *,
    now: datetime | None = None,
    step_seconds: int = LIFECYCLE_STEP_SECONDS,
) -> dict[str, Any]:
    """Return live simulated order status and timeline for an order owned by the user."""
    order = store.get_order(order_id)
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.")
    if order["user_id"] != user["id"]:
        raise CommerceError("FORBIDDEN", "You do not have access to this order.")

    new_status, new_step = simulate_order_status(order, now=now, step_seconds=step_seconds)
    if new_status != order["status"] or new_step != int(order.get("status_step", 0)):
        updated = store.update_order(order_id, {"status": new_status, "status_step": new_step})
        if updated is not None:
            order = updated

    items = store.list_order_items(order_id)
    restaurant = store.get_restaurant(order["restaurant_id"])
    dist_km = None
    if restaurant is not None:
        dist_km = haversine_km(
            float(restaurant["lat"]),
            float(restaurant["lng"]),
            float(order["delivery_lat"]),
            float(order["delivery_lng"]),
        )
    return _format_order_response(order, items, restaurant, distance_km=dist_km)


def cancel_order(
    store: Store,
    user: dict[str, Any],
    order_id: str,
    reason: str = "",
    *,
    now: datetime | None = None,
    step_seconds: int = LIFECYCLE_STEP_SECONDS,
) -> dict[str, Any]:
    """Cancel an order if owned by user and before OUT_FOR_DELIVERY/DELIVERED."""
    order = store.get_order(order_id)
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.")
    if order["user_id"] != user["id"]:
        raise CommerceError("FORBIDDEN", "You do not have access to this order.")

    # Sync simulated status before checking cancellability
    current_status, current_step = simulate_order_status(
        order, now=now, step_seconds=step_seconds
    )
    if current_status != order["status"] or current_step != int(order.get("status_step", 0)):
        updated_sync = store.update_order(
            order_id, {"status": current_status, "status_step": current_step}
        )
        if updated_sync is not None:
            order = updated_sync

    if order["status"] == "CANCELLED":
        raise CommerceError("ALREADY_CANCELLED", "Order is already cancelled.")
    if order["status"] not in CANCELLABLE_STATUSES:
        raise CommerceError(
            "CANNOT_CANCEL",
            f"Order cannot be cancelled once status is '{order['status']}'.",
            details={"status": order["status"]},
        )

    now_utc = _now_utc(now)
    cancelled = store.update_order(
        order_id,
        {
            "status": "CANCELLED",
            "cancel_reason": (reason or "Cancelled by user").strip(),
            "cancelled_at": now_utc,
        },
    )
    if cancelled is None:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' not found.")
    items = store.list_order_items(order_id)
    restaurant = store.get_restaurant(cancelled["restaurant_id"])
    return _format_order_response(cancelled, items, restaurant)
