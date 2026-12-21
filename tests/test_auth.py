"""Offline unit tests for auth, JWT, city defaults, and core FastAPI endpoints."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from backend.api.main import create_app
from backend.auth.security import (
    AuthError,
    create_access_token,
    decode_access_token,
    get_city_center,
    hash_password,
    verify_password,
)
from backend.db.store import InMemoryStore


def _client() -> tuple[TestClient, InMemoryStore]:
    store = InMemoryStore()
    return TestClient(create_app(store=store)), store


def test_password_hashing_and_verification() -> None:
    pw_hash = hash_password("s3cr3t-pass")
    assert pw_hash != "s3cr3t-pass"
    assert verify_password("s3cr3t-pass", pw_hash) is True
    assert verify_password("wrong-pass", pw_hash) is False
    assert verify_password("s3cr3t-pass", None) is False


def test_jwt_roundtrip_and_expiry() -> None:
    token = create_access_token("usr-123", extra_claims={"is_eval": True})
    claims = decode_access_token(f"Bearer {token}")
    assert claims["sub"] == "usr-123"
    assert claims["is_eval"] is True

    expired = create_access_token("usr-123", expires_hours=-1)
    with pytest.raises(AuthError) as exc:
        decode_access_token(expired)
    assert exc.value.code == "TOKEN_EXPIRED"

    with pytest.raises(AuthError) as exc_bad:
        decode_access_token("not.a.valid.jwt")
    assert exc_bad.value.code == "INVALID_TOKEN"


@pytest.mark.parametrize(
    "city",
    ["Bengaluru", "Chennai", "Delhi", "Hyderabad", "Mumbai", "Pune", "bangalore", "New Delhi"],
)
def test_city_center_defaults(city: str) -> None:
    info = get_city_center(city)
    assert -90 <= info["lat"] <= 90
    assert -180 <= info["lng"] <= 180
    assert info["address"]


def test_health_endpoint() -> None:
    client, _ = _client()
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_eval_token_exact_contract_and_isolation() -> None:
    client, _ = _client()
    res1 = client.post(
        "/api/eval/token",
        json={
            "diet": "jain",
            "allergens": ["peanuts", "milk"],
            "city": "Mumbai",
            "budget": 650,
        },
    )
    assert res1.status_code == 200
    body1 = res1.json()
    assert list(body1.keys()) == ["token"]

    res2 = client.post(
        "/api/eval/token",
        json={
            "diet": "veg",
            "allergens": ["prawns"],
            "city": "Delhi",
            "budget": 400,
        },
    )
    assert res2.status_code == 200
    token1 = body1["token"]
    token2 = res2.json()["token"]
    assert token1 != token2

    prof1 = client.get("/api/profile", headers={"Authorization": f"Bearer {token1}"})
    assert prof1.status_code == 200
    p1 = prof1.json()
    assert p1["diet"] == "jain"
    assert p1["allergens"] == ["dairy", "peanut"]
    assert p1["city"] == "Mumbai"
    assert p1["default_budget"] == 650
    assert p1["is_eval"] is True

    prof2 = client.get("/api/profile", headers={"Authorization": f"Bearer {token2}"})
    assert prof2.status_code == 200
    assert prof2.json()["id"] != p1["id"]
    assert prof2.json()["allergens"] == ["shellfish"]


def test_eval_token_rejects_invalid_inputs() -> None:
    client, _ = _client()
    bad_diet = client.post(
        "/api/eval/token",
        json={"diet": "carnivore", "allergens": [], "city": "Mumbai", "budget": 500},
    )
    assert bad_diet.status_code == 400

    bad_city = client.post(
        "/api/eval/token",
        json={"diet": "veg", "allergens": [], "city": "Atlantis", "budget": 500},
    )
    assert bad_city.status_code == 400


def test_signup_login_and_profile_update() -> None:
    client, _ = _client()
    signup = client.post(
        "/api/auth/signup",
        json={
            "email": "Ritik@Example.com",
            "password": "strong-password",
            "name": "Ritik",
            "diet": "eggetarian",
            "allergens": ["tree nuts"],
            "city": "Pune",
            "default_budget": 700,
        },
    )
    assert signup.status_code == 201
    token = signup.json()["token"]
    assert "password_hash" not in signup.json()["user"]
    assert signup.json()["user"]["allergens"] == ["tree_nut"]

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/signup",
        json={
            "email": "ritik@example.com",
            "password": "another-password",
            "city": "Pune",
        },
    )
    assert dup.status_code == 409

    # Wrong password rejected
    bad_login = client.post(
        "/api/auth/login",
        json={"email": "ritik@example.com", "password": "wrong"},
    )
    assert bad_login.status_code == 401

    # Valid login works
    good_login = client.post(
        "/api/auth/login",
        json={"email": "ritik@example.com", "password": "strong-password"},
    )
    assert good_login.status_code == 200
    assert good_login.json()["token"]

    # Profile update works
    upd = client.put(
        "/api/profile",
        headers={"Authorization": f"Bearer {token}"},
        json={
            "diet": "veg",
            "allergens": ["eggs", "cheese"],
            "city": "Hyderabad",
            "default_budget": 900,
        },
    )
    assert upd.status_code == 200
    updated = upd.json()
    assert updated["diet"] == "veg"
    assert updated["allergens"] == ["dairy", "egg"]
    assert updated["city"] == "Hyderabad"
    assert updated["default_budget"] == 900

    # Missing auth returns 401
    assert client.get("/api/profile").status_code == 401
