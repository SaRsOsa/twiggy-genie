"""Offline unit tests for Group Orders and Structured Logging."""

from __future__ import annotations

import json
import logging
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.db.store import InMemoryStore
from backend.logging_config import (
    REDACTED,
    RedactingJsonFormatter,
    redact_value,
    request_id_var,
    sanitize_string,
)


def _sample_catalog() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    restaurants = [
        {
            "id": "R001",
            "name": "Spice Garden",
            "city": "Bengaluru",
            "cuisine": "North Indian",
            "description": "Warm homestyle curries and tandoor breads.",
            "lat": 12.972,
            "lng": 77.595,
            "rating": 4.6,
            "open_hours": "10:00-23:00",
            "is_open": True,
            "price_band": 2,
        },
        {
            "id": "R002",
            "name": "Closed Bistro",
            "city": "Bengaluru",
            "cuisine": "Continental",
            "description": "Currently shut for renovation.",
            "lat": 12.975,
            "lng": 77.598,
            "rating": 4.2,
            "open_hours": "12:00-15:00",
            "is_open": False,
            "price_band": 2,
        },
        {
            "id": "R003",
            "name": "Coastal Bowl",
            "city": "Bengaluru",
            "cuisine": "South Indian",
            "description": "Fresh coastal specials.",
            "lat": 12.970,
            "lng": 77.590,
            "rating": 4.5,
            "open_hours": "11:00-23:00",
            "is_open": True,
            "price_band": 2,
        },
    ]
    dishes = [
        {
            "id": "D0001",
            "restaurant_id": "R001",
            "name": "Jain Dal Tadka",
            "veg_type": "veg",
            "jain_friendly": True,
            "spice_level": 2,
            "allergens": [],
            "price": 220,
            "prep_minutes": 15,
            "rating": 4.6,
        },
        {
            "id": "D0002",
            "restaurant_id": "R001",
            "name": "Peanut Paneer Curry",
            "veg_type": "veg",
            "jain_friendly": False,
            "spice_level": 3,
            "allergens": ["peanut", "dairy"],
            "price": 310,
            "prep_minutes": 20,
            "rating": 4.4,
        },
        {
            "id": "D0003",
            "restaurant_id": "R001",
            "name": "Egg Masala",
            "veg_type": "egg",
            "jain_friendly": False,
            "spice_level": 3,
            "allergens": [],
            "price": 260,
            "prep_minutes": 18,
            "rating": 4.3,
        },
        {
            "id": "D0004",
            "restaurant_id": "R001",
            "name": "Chicken Biryani",
            "veg_type": "nonveg",
            "jain_friendly": False,
            "spice_level": 4,
            "allergens": [],
            "price": 380,
            "prep_minutes": 25,
            "rating": 4.8,
        },
        {
            "id": "D0005",
            "restaurant_id": "R001",
            "name": "Royal Family Platter",
            "veg_type": "veg",
            "jain_friendly": True,
            "spice_level": 2,
            "allergens": [],
            "price": 1000,
            "prep_minutes": 30,
            "rating": 4.7,
        },
        {
            "id": "D0006",
            "restaurant_id": "R003",
            "name": "Malabar Prawn Curry",
            "veg_type": "nonveg",
            "jain_friendly": False,
            "spice_level": 4,
            "allergens": ["shellfish"],
            "price": 450,
            "prep_minutes": 22,
            "rating": 4.7,
        },
        {
            "id": "D0007",
            "restaurant_id": "R002",
            "name": "Closed Pasta",
            "veg_type": "veg",
            "jain_friendly": False,
            "spice_level": 1,
            "allergens": ["gluten"],
            "price": 300,
            "prep_minutes": 20,
            "rating": 4.1,
        },
    ]
    return restaurants, dishes


def _setup() -> tuple[TestClient, InMemoryStore, str, str]:
    restaurants, dishes = _sample_catalog()
    store = InMemoryStore(restaurants=restaurants, dishes=dishes)
    app = create_app(store=store)
    client = TestClient(app)

    host_signup = client.post(
        "/api/auth/signup",
        json={
            "email": "host@example.com",
            "password": "password123",
            "name": "Aarav",
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "default_budget": 1000,
        },
    )
    assert host_signup.status_code == 201
    host_token = host_signup.json()["token"]

    other_signup = client.post(
        "/api/auth/signup",
        json={
            "email": "other@example.com",
            "password": "password123",
            "name": "Riya",
            "diet": "nonveg",
            "allergens": [],
            "city": "Bengaluru",
            "default_budget": 1000,
        },
    )
    assert other_signup.status_code == 201
    other_token = other_signup.json()["token"]

    return client, store, host_token, other_token


def _create_group(client: TestClient, host_token: str, restaurant_id: str = "R001") -> str:
    res = client.post(
        "/api/group-orders",
        json={"restaurant_id": restaurant_id},
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["status"] == "OPEN"
    assert body["is_host"] is True
    assert body["share_path"] == f"/group/{body['code']}"
    return body["code"]


def test_create_group_requires_auth_and_open_restaurant() -> None:
    client, _store, host_token, _other = _setup()

    unauth = client.post("/api/group-orders", json={"restaurant_id": "R001"})
    assert unauth.status_code == 401

    closed = client.post(
        "/api/group-orders",
        json={"restaurant_id": "R002"},
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert closed.status_code == 400
    assert closed.json()["code"] == "RESTAURANT_CLOSED"


def test_friend_diet_and_allergen_guardrails_enforced() -> None:
    client, _store, host_token, _other = _setup()
    code = _create_group(client, host_token)

    # Veg friend cannot add nonveg dish (no login required)
    veg_nonveg = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Meera",
            "diet": "veg",
            "allergens": [],
            "dish_id": "D0004",
            "quantity": 1,
        },
    )
    assert veg_nonveg.status_code == 400
    assert veg_nonveg.json()["code"] == "DIET_VIOLATION"

    # Jain friend cannot add non-Jain veg dish
    jain_bad = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Kiran",
            "diet": "jain",
            "allergens": [],
            "dish_id": "D0002",
            "quantity": 1,
        },
    )
    assert jain_bad.status_code == 400
    assert jain_bad.json()["code"] == "DIET_VIOLATION"

    # Friend with peanut synonym ('peanuts') blocked from Peanut Paneer Curry
    peanut_bad = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Dev",
            "diet": "veg",
            "allergens": ["peanuts"],
            "dish_id": "D0002",
            "quantity": 1,
        },
    )
    assert peanut_bad.status_code == 400
    assert peanut_bad.json()["code"] == "ALLERGEN_VIOLATION"

    # Friend with milk synonym ('milk' -> 'dairy') blocked from Peanut Paneer Curry
    milk_bad = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Dev",
            "diet": "veg",
            "allergens": ["milk"],
            "dish_id": "D0002",
            "quantity": 1,
        },
    )
    assert milk_bad.status_code == 400
    assert milk_bad.json()["code"] == "ALLERGEN_VIOLATION"

    # Friend with egg allergen blocked from veg_type=='egg' even when allergens list is empty
    egg_bad = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Neha",
            "diet": "eggetarian",
            "allergens": ["eggs"],
            "dish_id": "D0003",
            "quantity": 1,
        },
    )
    assert egg_bad.status_code == 400
    assert egg_bad.json()["code"] == "ALLERGEN_VIOLATION"

    # Safe Jain dish succeeds without login
    ok = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Kiran",
            "diet": "jain",
            "allergens": ["peanuts", "milk"],
            "dish_id": "D0001",
            "quantity": 1,
        },
    )
    assert ok.status_code == 201
    assert ok.json()["item_count"] == 1


def test_wrong_restaurant_dish_and_closed_restaurant_rejected() -> None:
    client, store, host_token, _other = _setup()
    code = _create_group(client, host_token, "R001")

    wrong = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Sam",
            "diet": "nonveg",
            "allergens": [],
            "dish_id": "D0006",  # belongs to R003
            "quantity": 1,
        },
    )
    assert wrong.status_code == 400
    assert wrong.json()["code"] == "WRONG_RESTAURANT"

    # Restaurant closes mid-session -> adding items and placing both reject
    assert client.post(
        f"/api/group-orders/{code}/items",
        json={"member_name": "Sam", "diet": "veg", "allergens": [], "dish_id": "D0001"},
    ).status_code == 201

    store.restaurants["R001"]["is_open"] = False

    add_closed = client.post(
        f"/api/group-orders/{code}/items",
        json={"member_name": "Sam", "diet": "veg", "allergens": [], "dish_id": "D0001"},
    )
    assert add_closed.status_code == 400
    assert add_closed.json()["code"] == "RESTAURANT_CLOSED"

    place_closed = client.post(
        f"/api/group-orders/{code}/place",
        json={"confirm_high_value": False},
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert place_closed.status_code == 400
    assert place_closed.json()["code"] == "RESTAURANT_CLOSED"


def test_non_host_place_returns_403_and_public_read_hides_host_flag() -> None:
    client, _store, host_token, other_token = _setup()
    code = _create_group(client, host_token)

    client.post(
        f"/api/group-orders/{code}/items",
        json={"member_name": "Friend", "diet": "veg", "allergens": [], "dish_id": "D0001"},
    )

    # Public read works with no auth and marks is_host=False
    public_get = client.get(f"/api/group-orders/{code}")
    assert public_get.status_code == 200
    assert public_get.json()["is_host"] is False
    assert "host@example.com" not in json.dumps(public_get.json())

    # Unauthenticated place -> 401
    unauth = client.post(f"/api/group-orders/{code}/place", json={"confirm_high_value": False})
    assert unauth.status_code == 401

    # Different authenticated user -> 403
    non_host = client.post(
        f"/api/group-orders/{code}/place",
        json={"confirm_high_value": False},
        headers={"Authorization": f"Bearer {other_token}"},
    )
    assert non_host.status_code == 403
    assert non_host.json()["code"] == "FORBIDDEN"


def test_per_member_split_math_and_item_removal() -> None:
    client, _store, host_token, _other = _setup()
    code = _create_group(client, host_token)

    # Member 1: 1 x D0001 (₹220)
    r1 = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Aarav",
            "diet": "jain",
            "allergens": [],
            "dish_id": "D0001",
            "quantity": 1,
        },
    )
    assert r1.status_code == 201

    # Member 2: 1 x D0004 (₹380)
    r2 = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Riya",
            "diet": "nonveg",
            "allergens": [],
            "dish_id": "D0004",
            "quantity": 1,
        },
    )
    assert r2.status_code == 201

    # Member 3: 1 x D0003 (₹260) — also tests ₹40 / 3 exact rounding
    r3 = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Kabir",
            "diet": "eggetarian",
            "allergens": [],
            "dish_id": "D0003",
            "quantity": 1,
        },
    )
    assert r3.status_code == 201
    summary = r3.json()

    expected_subtotal = 220 + 380 + 260  # 860
    expected_delivery = 40
    expected_tax = round(expected_subtotal * 0.05)  # 43
    expected_total = expected_subtotal + expected_delivery + expected_tax  # 943

    assert summary["subtotal"] == expected_subtotal
    assert summary["delivery_fee"] == expected_delivery
    assert summary["taxes"] == expected_tax
    assert summary["total"] == expected_total
    assert summary["requires_high_value_confirm"] is False

    members = summary["members"]
    assert len(members) == 3
    assert sum(m["subtotal"] for m in members) == expected_subtotal
    assert sum(m["delivery_share"] for m in members) == expected_delivery
    assert sum(m["tax_share"] for m in members) == expected_tax
    assert sum(m["total"] for m in members) == expected_total
    for m in members:
        assert m["total"] == m["subtotal"] + m["delivery_share"] + m["tax_share"]

    # Remove Kabir's item while OPEN
    kabir_item_id = members[2]["items"][0]["id"]
    after_del = client.delete(f"/api/group-orders/{code}/items/{kabir_item_id}")
    assert after_del.status_code == 200
    body_del = after_del.json()
    assert body_del["member_count"] == 2
    assert body_del["subtotal"] == 600
    assert body_del["delivery_fee"] == 40
    assert body_del["taxes"] == 30
    assert body_del["total"] == 670
    assert [m["delivery_share"] for m in body_del["members"]] == [20, 20]
    assert [m["tax_share"] for m in body_del["members"]] == [11, 19]


def test_high_value_confirm_gate_and_real_order_creation() -> None:
    client, store, host_token, _other = _setup()
    # Add an item to host's personal cart to verify placing a group order does NOT clear it
    host_user = store.get_user_by_email("host@example.com")
    assert host_user is not None
    store.upsert_cart_item(host_user["id"], "D0001", "R001", 1)

    code = _create_group(client, host_token)
    add_res = client.post(
        f"/api/group-orders/{code}/items",
        json={
            "member_name": "Team",
            "diet": "jain",
            "allergens": [],
            "dish_id": "D0005",  # ₹1,000 x 2 = ₹2,000 subtotal -> ₹2,140 total (> ₹2,000)
            "quantity": 2,
        },
    )
    assert add_res.status_code == 201
    summary = add_res.json()
    assert summary["subtotal"] == 2000
    assert summary["taxes"] == 100
    assert summary["delivery_fee"] == 40
    assert summary["total"] == 2140
    assert summary["requires_high_value_confirm"] is True

    # Missing high-value confirm -> rejected
    blocked = client.post(
        f"/api/group-orders/{code}/place",
        json={"confirm_high_value": False},
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert blocked.status_code == 400
    assert blocked.json()["code"] == "HIGH_VALUE_CONFIRM_REQUIRED"

    # Explicit confirm -> creates real order & marks group PLACED
    placed = client.post(
        f"/api/group-orders/{code}/place",
        json={"confirm_high_value": True},
        headers={"Authorization": f"Bearer {host_token}"},
    )
    assert placed.status_code == 200, placed.text
    placed_body = placed.json()
    assert placed_body["group"]["status"] == "PLACED"
    order_id = placed_body["order"]["order_id"]
    assert placed_body["group"]["order_id"] == order_id
    assert placed_body["order"]["high_value_confirmed"] is True
    assert placed_body["order"]["total"] == 2140

    # Real order persisted in orders + order_items
    assert store.get_order(order_id) is not None
    assert len(store.list_order_items(order_id)) == 1

    # Host's personal cart untouched
    assert len(store.get_cart_items(host_user["id"])) == 1

    # Cannot add/remove/re-place after PLACED
    item_id = summary["items"][0]["id"]
    assert client.delete(f"/api/group-orders/{code}/items/{item_id}").status_code == 409
    assert (
        client.post(
            f"/api/group-orders/{code}/place",
            json={"confirm_high_value": True},
            headers={"Authorization": f"Bearer {host_token}"},
        ).status_code
        == 409
    )


def test_expired_group_order_rejects_mutations() -> None:
    client, store, host_token, _other = _setup()
    code = _create_group(client, host_token)
    store.group_orders[code]["expires_at"] = datetime.now(UTC) - timedelta(minutes=1)

    res = client.post(
        f"/api/group-orders/{code}/items",
        json={"member_name": "Late", "diet": "veg", "allergens": [], "dish_id": "D0001"},
    )
    assert res.status_code == 409
    assert res.json()["code"] == "GROUP_EXPIRED"


@pytest.mark.parametrize(
    "raw",
    [
        "Authorization: Bearer super-secret-jwt-value",
        "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1MSJ9.abc123def456",
        "GEMINI_API_KEY=AIzaSyDummySecretValue1234567890",
        "password=my-top-secret-pass",
    ],
)
def test_structured_logging_redacts_secrets_and_sets_request_id(raw: str) -> None:
    sanitized = sanitize_string(raw)
    assert "super-secret-jwt-value" not in sanitized
    assert "abc123def456" not in sanitized
    assert "AIzaSyDummySecretValue1234567890" not in sanitized
    assert "my-top-secret-pass" not in sanitized
    assert REDACTED in sanitized

    redacted_dict = redact_value(
        {
            "authorization": "Bearer secret",
            "password": "pw",
            "gemini_api_key": "k",
            "method": "GET",
        }
    )
    assert redacted_dict["authorization"] == REDACTED
    assert redacted_dict["password"] == REDACTED
    assert redacted_dict["gemini_api_key"] == REDACTED
    assert redacted_dict["method"] == "GET"

    token = request_id_var.set("req-test-123")
    try:
        formatter = RedactingJsonFormatter()
        record = logging.LogRecord(
            name="twiggy.api",
            level=logging.INFO,
            pathname=__file__,
            lineno=1,
            msg="hello",
            args=(),
            exc_info=None,
        )
        record.event = "http.request"
        record.fields = {"method": "GET", "authorization": "Bearer xyz"}
        parsed = json.loads(formatter.format(record))
        assert parsed["request_id"] == "req-test-123"
        assert parsed["event"] == "http.request"
        assert parsed["authorization"] == REDACTED
    finally:
        request_id_var.reset(token)

    client, _store, _host, _other = _setup()
    res = client.get("/health", headers={"X-Request-ID": "custom-req-42"})
    assert res.status_code == 200
    assert res.headers["X-Request-ID"] == "custom-req-42"
