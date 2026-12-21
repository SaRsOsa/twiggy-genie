"""Initial core FastAPI REST endpoints for Twiggy Genie."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from backend.auth.security import (
    AuthError,
    create_access_token,
    decode_access_token,
    get_city_center,
    hash_password,
    verify_password,
)
from backend.db.store import PostgresStore, Store, StoreError
from backend.guardrails.checks import normalize_allergens, normalize_diet


class EvalTokenRequest(BaseModel):
    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: int = Field(ge=0)


class EvalTokenResponse(BaseModel):
    token: str


class SignupRequest(BaseModel):
    email: str = Field(min_length=3)
    password: str = Field(min_length=4)
    name: str = Field(default="User", min_length=1)
    diet: str = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Bengaluru"
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    default_budget: int = Field(default=500, ge=0)


class LoginRequest(BaseModel):
    email: str
    password: str


class ProfileUpdateRequest(BaseModel):
    name: str | None = None
    diet: str | None = None
    allergens: list[str] | None = None
    city: str | None = None
    address: str | None = None
    lat: float | None = None
    lng: float | None = None
    default_budget: int | None = Field(default=None, ge=0)


def _public_user(user: dict[str, Any]) -> dict[str, Any]:
    """Strip sensitive fields before returning a user profile."""
    created_at = user.get("created_at")
    updated_at = user.get("updated_at")
    return {
        "id": user["id"],
        "email": user.get("email"),
        "name": user.get("name", "Guest"),
        "diet": user["diet"],
        "allergens": list(user.get("allergens") or []),
        "city": user["city"],
        "address": user["address"],
        "lat": float(user["lat"]),
        "lng": float(user["lng"]),
        "default_budget": int(user["default_budget"]),
        "is_eval": bool(user.get("is_eval", False)),
        "created_at": created_at.isoformat() if isinstance(created_at, datetime) else created_at,
        "updated_at": updated_at.isoformat() if isinstance(updated_at, datetime) else updated_at,
    }


def _resolve_store(request: Request) -> Store:
    return request.app.state.store


def _require_user(
    authorization: str | None = Header(default=None),
    store: Store = Depends(_resolve_store),
) -> dict[str, Any]:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization Bearer token.",
        )
    try:
        claims = decode_access_token(authorization)
    except AuthError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=exc.message,
        ) from exc

    user = store.get_user_by_id(claims["sub"])
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authenticated user no longer exists.",
        )
    return user


def create_app(store: Store | None = None) -> FastAPI:
    """Create the FastAPI application with an injectable Store."""
    application = FastAPI(title="Twiggy Genie API", version="0.1.0")
    application.state.store = store if store is not None else PostgresStore()

    application.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @application.post("/api/eval/token", response_model=EvalTokenResponse)
    def issue_eval_token(
        payload: EvalTokenRequest,
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, str]:
        try:
            diet = normalize_diet(payload.diet)
            allergens = normalize_allergens(payload.allergens)
            city_info = get_city_center(payload.city)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        user_id = f"eval-{uuid.uuid4().hex}"
        user = repo.create_user(
            {
                "id": user_id,
                "email": None,
                "password_hash": None,
                "name": f"Eval User ({city_info['city']})",
                "diet": diet,
                "allergens": allergens,
                "city": city_info["city"],
                "address": city_info["address"],
                "lat": city_info["lat"],
                "lng": city_info["lng"],
                "default_budget": int(payload.budget),
                "is_eval": True,
            }
        )
        token = create_access_token(user["id"], extra_claims={"is_eval": True})
        return {"token": token}

    @application.post("/api/auth/signup", status_code=status.HTTP_201_CREATED)
    def signup(
        payload: SignupRequest,
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        email = payload.email.strip().lower()
        if "@" not in email:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Please provide a valid email address.",
            )
        try:
            diet = normalize_diet(payload.diet)
            allergens = normalize_allergens(payload.allergens)
            city_info = get_city_center(payload.city)
            pw_hash = hash_password(payload.password)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        user_id = f"usr-{uuid.uuid4().hex}"
        try:
            user = repo.create_user(
                {
                    "id": user_id,
                    "email": email,
                    "password_hash": pw_hash,
                    "name": payload.name.strip() or "User",
                    "diet": diet,
                    "allergens": allergens,
                    "city": city_info["city"],
                    "address": (payload.address or "").strip() or city_info["address"],
                    "lat": city_info["lat"] if payload.lat is None else float(payload.lat),
                    "lng": city_info["lng"] if payload.lng is None else float(payload.lng),
                    "default_budget": int(payload.default_budget),
                    "is_eval": False,
                }
            )
        except StoreError as exc:
            if exc.code == "EMAIL_EXISTS":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=exc.message,
                ) from exc
            raise

        token = create_access_token(user["id"])
        return {"token": token, "user": _public_user(user)}

    @application.post("/api/auth/login")
    def login(
        payload: LoginRequest,
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        email = payload.email.strip().lower()
        user = repo.get_user_by_email(email)
        if user is None or not verify_password(payload.password, user.get("password_hash")):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid email or password.",
            )
        token = create_access_token(user["id"])
        return {"token": token, "user": _public_user(user)}

    @application.get("/api/profile")
    def get_profile(user: dict[str, Any] = Depends(_require_user)) -> dict[str, Any]:
        return _public_user(user)

    @application.put("/api/profile")
    def update_profile(
        payload: ProfileUpdateRequest,
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        updates: dict[str, Any] = {}
        try:
            if payload.name is not None:
                name = payload.name.strip()
                if not name:
                    raise ValueError("Name cannot be empty.")
                updates["name"] = name
            if payload.diet is not None:
                updates["diet"] = normalize_diet(payload.diet)
            if payload.allergens is not None:
                updates["allergens"] = normalize_allergens(payload.allergens)
            if payload.city is not None:
                city_info = get_city_center(payload.city)
                updates["city"] = city_info["city"]
                # Refresh default address/coordinates if caller changed city without explicit values
                if payload.address is None:
                    updates["address"] = city_info["address"]
                if payload.lat is None:
                    updates["lat"] = city_info["lat"]
                if payload.lng is None:
                    updates["lng"] = city_info["lng"]
            if payload.address is not None:
                addr = payload.address.strip()
                if not addr:
                    raise ValueError("Address cannot be empty.")
                updates["address"] = addr
            if payload.lat is not None:
                updates["lat"] = float(payload.lat)
            if payload.lng is not None:
                updates["lng"] = float(payload.lng)
            if payload.default_budget is not None:
                updates["default_budget"] = int(payload.default_budget)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=str(exc),
            ) from exc

        updated = repo.update_user(user["id"], updates)
        if updated is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found.",
            )
        return _public_user(updated)

    return application


app = create_app()
