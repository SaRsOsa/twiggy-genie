"""Initial core FastAPI REST endpoints for Twiggy Genie."""

from __future__ import annotations

import json
import logging
import os
import re
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field
from starlette.datastructures import MutableHeaders
from starlette.routing import Route
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.agent.genie import LLMCaller, format_chat_history_response, stream_chat_turn
from backend.auth.security import (
    AuthError,
    create_access_token,
    decode_access_token,
    get_city_center,
    hash_password,
    verify_password,
)
from backend.commerce import group_orders as group_service
from backend.commerce import service as commerce
from backend.commerce.service import CommerceError
from backend.config import DATABASE_URL
from backend.db.schema import init_schema
from backend.db.store import PostgresStore, Store, StoreError
from backend.guardrails.checks import GuardrailError, normalize_allergens, normalize_diet
from backend.logging_config import configure_logging, get_logger, log_event, request_id_var
from backend.mcp_server.server import build_mcp_bundle

logger = get_logger("api")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._\-]{1,64}$")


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


class ChatStreamRequest(BaseModel):
    message: str = Field(min_length=1)
    session_id: str | None = None
    confirm_action: bool = False


class AdvanceOrderRequest(BaseModel):
    target_status: str | None = None


class CreateGroupOrderRequest(BaseModel):
    restaurant_id: str = Field(min_length=1)


class AddGroupItemRequest(BaseModel):
    member_name: str = Field(min_length=1, max_length=60)
    diet: str = "nonveg"
    allergens: list[str] = Field(default_factory=list)
    dish_id: str = Field(min_length=1)
    quantity: int = Field(default=1, ge=1)


class PlaceGroupOrderRequest(BaseModel):
    confirm_high_value: bool = False


def _extract_bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing Authorization Bearer token.",
        )
    parts = authorization.strip().split(None, 1)
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip()
    return authorization.strip()


def _format_sse(event: str, payload: dict[str, Any]) -> str:
    data = json.dumps(payload, ensure_ascii=False, default=str)
    return f"event: {event}\ndata: {data}\n\n"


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


def _optional_user(
    authorization: str | None = Header(default=None),
    store: Store = Depends(_resolve_store),
) -> dict[str, Any] | None:
    if not authorization:
        return None
    try:
        claims = decode_access_token(authorization)
    except AuthError:
        return None
    return store.get_user_by_id(claims["sub"])


def _group_error_response(
    status_code: int,
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"detail": message, "code": code, "details": details or {}},
    )


def _get_cors_origins() -> list[str]:
    origins = ["http://localhost:3000", "http://127.0.0.1:3000"]
    raw = os.getenv("CORS_ORIGINS", "")
    for item in raw.split(","):
        origin = item.strip().rstrip("/")
        if origin and origin not in origins:
            origins.append(origin)
    return origins


class StructuredLoggingMiddleware:
    """Pure ASGI middleware for X-Request-ID propagation and JSON request logs.

    Avoids Starlette's BaseHTTPMiddleware task group / memory stream wrapper so
    streaming SSE and Streamable HTTP `/mcp` disconnects or graceful shutdowns
    never raise `anyio.EndOfStream` or `RuntimeError: No response returned.`.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming_id = ""
        for key, value in scope.get("headers") or ():
            if key.lower() == b"x-request-id":
                incoming_id = value.decode("latin-1").strip()
                break
        req_id = incoming_id if _REQUEST_ID_RE.match(incoming_id) else uuid.uuid4().hex[:12]

        method = str(scope.get("method", ""))
        path = str(scope.get("path", ""))
        token_ctx = request_id_var.set(req_id)
        started = time.perf_counter()
        response_started = False
        status_code: int | None = None

        async def send_wrapper(message: Message) -> None:
            nonlocal response_started, status_code
            if message["type"] == "http.response.start":
                response_started = True
                status_code = int(message["status"])
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = req_id
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        except Exception as exc:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            logger.exception(
                "Unhandled exception during request",
                extra={
                    "event": "http.exception",
                    "fields": {
                        "method": method,
                        "path": path,
                        "duration_ms": duration_ms,
                        "error_type": type(exc).__name__,
                    },
                },
            )
            if response_started:
                raise
            response = JSONResponse(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                content={"detail": "Internal server error.", "request_id": req_id},
                headers={"X-Request-ID": req_id},
            )
            await response(scope, receive, send)
            return
        else:
            duration_ms = round((time.perf_counter() - started) * 1000, 2)
            log_event(
                logger,
                logging.INFO,
                "http.request",
                f"{method} {path} {status_code if status_code is not None else 0}",
                method=method,
                path=path,
                status_code=status_code,
                duration_ms=duration_ms,
            )
        finally:
            request_id_var.reset(token_ctx)


def create_app(
    store: Store | None = None,
    llm_caller: LLMCaller | None = None,
) -> FastAPI:
    """Create the FastAPI application with an injectable Store and mounted `/mcp`."""
    configure_logging()
    resolved_store: Store = store if store is not None else PostgresStore()
    mcp_bundle = build_mcp_bundle(resolved_store)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        if isinstance(resolved_store, PostgresStore):
            effective_dsn = resolved_store._dsn or DATABASE_URL
            if effective_dsn:
                try:
                    init_schema(dsn=effective_dsn)
                    log_event(
                        logger,
                        logging.INFO,
                        "db.schema_ready",
                        "Database schema verified (idempotent IF NOT EXISTS).",
                    )
                except Exception as exc:
                    log_event(
                        logger,
                        logging.ERROR,
                        "db.schema_init_failed",
                        f"Database schema initialization failed: {exc}",
                        error_type=type(exc).__name__,
                    )
                    raise
            else:
                log_event(
                    logger,
                    logging.WARNING,
                    "db.schema_skipped",
                    "DATABASE_URL is not configured; skipping startup init_schema.",
                )
        async with mcp_bundle.server.session_manager.run():
            yield

    application = FastAPI(
        title="Twiggy Genie API",
        version="0.1.0",
        lifespan=lifespan,
    )
    application.state.store = resolved_store
    application.state.mcp_server = mcp_bundle.server
    application.state.llm_caller = llm_caller

    application.add_middleware(StructuredLoggingMiddleware)

    application.add_middleware(
        CORSMiddleware,
        allow_origins=_get_cors_origins(),
        allow_origin_regex=r"https://.*\.vercel\.app",
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["Mcp-Session-Id", "Mcp-Protocol-Version", "X-Request-ID"],
    )

    # Mount /mcp and /mcp/ directly as ASGI Routes so /mcp never 307-redirects to /mcp/.
    application.router.routes.append(
        Route("/mcp", endpoint=mcp_bundle.asgi_app, include_in_schema=False)
    )
    application.router.routes.append(
        Route("/mcp/", endpoint=mcp_bundle.asgi_app, include_in_schema=False)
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

    # Minimal read-only REST convenience endpoints for the frontend UI (all ordering uses /mcp).
    @application.get("/api/restaurants")
    def list_restaurants_read(
        query: str | None = None,
        city: str | None = None,
        cuisine: str | None = None,
        open_only: bool = False,
        max_price_band: int | None = None,
        min_rating: float | None = None,
        limit: int = 20,
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        return commerce.search_restaurants(
            repo,
            user,
            query=query,
            city=city,
            cuisine=cuisine,
            open_only=open_only,
            max_price_band=max_price_band,
            min_rating=min_rating,
            limit=limit,
        )

    @application.get("/api/restaurants/{restaurant_id}/menu")
    def get_menu_read(
        restaurant_id: str,
        query: str | None = None,
        veg_only: bool = False,
        jain_only: bool = False,
        max_price: int | None = None,
        max_spice: int | None = None,
        diet_safe_only: bool = False,
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        try:
            return commerce.get_menu(
                repo,
                user,
                restaurant_id=restaurant_id,
                query=query,
                veg_only=veg_only,
                jain_only=jain_only,
                max_price=max_price,
                max_spice=max_spice,
                diet_safe_only=diet_safe_only,
            )
        except CommerceError as exc:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=exc.message,
            ) from exc

    @application.get("/api/cart")
    def get_cart_read(
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        return commerce.view_cart(repo, user)

    @application.delete("/api/cart/items/{dish_id}")
    def remove_cart_item_endpoint(
        dish_id: str,
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        try:
            return commerce.remove_from_cart(repo, user, dish_id)
        except CommerceError as exc:
            http_code = (
                status.HTTP_404_NOT_FOUND
                if exc.code == "CART_ITEM_NOT_FOUND"
                else status.HTTP_400_BAD_REQUEST
            )
            raise HTTPException(status_code=http_code, detail=exc.message) from exc

    @application.delete("/api/cart")
    def clear_cart_endpoint(
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        return commerce.clear_cart(repo, user)

    @application.get("/api/orders")
    def list_orders_read(
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        orders = [
            commerce.track_order(repo, user, o["id"])
            for o in repo.list_user_orders(user["id"])
        ]
        return {"count": len(orders), "orders": orders}

    @application.post("/api/orders/{order_id}/advance")
    def advance_order_step(
        order_id: str,
        payload: AdvanceOrderRequest | None = None,
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        existing = repo.get_order(order_id)
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Order '{order_id}' not found.",
            )
        if existing["user_id"] != user["id"]:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="You do not have access to this order.",
            )
        target = payload.target_status if payload is not None else None
        try:
            updated = commerce.advance_order(repo, order_id, target_status=target)
        except CommerceError as exc:
            http_code = (
                status.HTTP_409_CONFLICT
                if exc.code in {"ORDER_CANCELLED", "ORDER_DELIVERED"}
                else status.HTTP_400_BAD_REQUEST
            )
            raise HTTPException(status_code=http_code, detail=exc.message) from exc

        items = repo.list_order_items(order_id)
        restaurant = repo.get_restaurant(updated["restaurant_id"])
        dist_km = None
        if restaurant is not None:
            dist_km = commerce.haversine_km(
                float(restaurant["lat"]),
                float(restaurant["lng"]),
                float(updated["delivery_lat"]),
                float(updated["delivery_lng"]),
            )
        return commerce._format_order_response(
            updated,
            items,
            restaurant,
            distance_km=dist_km,
        )

    @application.post("/api/chat/stream")
    async def chat_stream(
        payload: ChatStreamRequest,
        request: Request,
        authorization: str | None = Header(default=None),
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> StreamingResponse:
        token = _extract_bearer_token(authorization)
        active_caller = getattr(request.app.state, "llm_caller", None)

        async def event_generator() -> AsyncIterator[str]:
            try:
                async for event_name, event_payload in stream_chat_turn(
                    store=repo,
                    user=user,
                    message=payload.message,
                    bearer_token=token,
                    session_id=payload.session_id,
                    confirm_action=payload.confirm_action,
                    mcp_asgi_app=request.app,
                    llm_caller=active_caller,
                ):
                    yield _format_sse(event_name, event_payload)
            except Exception as exc:
                yield _format_sse(
                    "error",
                    {"code": type(exc).__name__, "message": str(exc)},
                )

        return StreamingResponse(
            event_generator(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @application.get("/api/chat/history")
    def chat_history(
        session_id: str | None = None,
        limit: int = 40,
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> dict[str, Any]:
        return format_chat_history_response(
            repo,
            user["id"],
            session_id=session_id,
            limit=limit,
        )

    # --- Bonus: Group Orders via Shared Link ---

    @application.post("/api/group-orders", status_code=status.HTTP_201_CREATED)
    def create_group_order_endpoint(
        payload: CreateGroupOrderRequest,
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> Any:
        try:
            return group_service.create_group_order(repo, user, payload.restaurant_id)
        except GuardrailError as exc:
            log_event(
                logger,
                logging.WARNING,
                "guardrail.rejected",
                f"Group order creation rejected: {exc.code}",
                source="group_orders.create",
                code=exc.code,
                user_id=user["id"],
                restaurant_id=payload.restaurant_id,
            )
            return _group_error_response(
                status.HTTP_400_BAD_REQUEST, exc.code, exc.message, exc.details
            )
        except CommerceError as exc:
            http_code = (
                status.HTTP_404_NOT_FOUND
                if exc.code == "RESTAURANT_NOT_FOUND"
                else status.HTTP_400_BAD_REQUEST
            )
            return _group_error_response(http_code, exc.code, exc.message, exc.details)

    @application.get("/api/group-orders/{code}")
    def get_group_order_endpoint(
        code: str,
        viewer: dict[str, Any] | None = Depends(_optional_user),
        repo: Store = Depends(_resolve_store),
    ) -> Any:
        try:
            return group_service.get_group_order_summary(repo, code, viewer_user=viewer)
        except CommerceError as exc:
            http_code = (
                status.HTTP_404_NOT_FOUND
                if exc.code in {"GROUP_NOT_FOUND", "RESTAURANT_NOT_FOUND"}
                else status.HTTP_400_BAD_REQUEST
            )
            return _group_error_response(http_code, exc.code, exc.message, exc.details)

    @application.post("/api/group-orders/{code}/items", status_code=status.HTTP_201_CREATED)
    def add_group_order_item_endpoint(
        code: str,
        payload: AddGroupItemRequest,
        viewer: dict[str, Any] | None = Depends(_optional_user),
        repo: Store = Depends(_resolve_store),
    ) -> Any:
        try:
            return group_service.add_group_order_item(
                repo,
                code,
                member_name=payload.member_name,
                diet=payload.diet,
                allergens=payload.allergens,
                dish_id=payload.dish_id,
                quantity=payload.quantity,
                viewer_user=viewer,
            )
        except GuardrailError as exc:
            log_event(
                logger,
                logging.WARNING,
                "guardrail.rejected",
                f"Group order item rejected: {exc.code}",
                source="group_orders.add_item",
                code=exc.code,
                group_code=code.strip().upper(),
                dish_id=payload.dish_id,
                diet=payload.diet,
            )
            return _group_error_response(
                status.HTTP_400_BAD_REQUEST, exc.code, exc.message, exc.details
            )
        except CommerceError as exc:
            if exc.code in {"GROUP_NOT_FOUND", "DISH_NOT_FOUND", "RESTAURANT_NOT_FOUND"}:
                http_code = status.HTTP_404_NOT_FOUND
            elif exc.code in {"GROUP_NOT_OPEN", "GROUP_EXPIRED"}:
                http_code = status.HTTP_409_CONFLICT
            else:
                http_code = status.HTTP_400_BAD_REQUEST
            return _group_error_response(http_code, exc.code, exc.message, exc.details)
        except ValueError as exc:
            return _group_error_response(
                status.HTTP_400_BAD_REQUEST, "INVALID_INPUT", str(exc)
            )

    @application.delete("/api/group-orders/{code}/items/{item_id}")
    def delete_group_order_item_endpoint(
        code: str,
        item_id: int,
        viewer: dict[str, Any] | None = Depends(_optional_user),
        repo: Store = Depends(_resolve_store),
    ) -> Any:
        try:
            return group_service.remove_group_order_item(
                repo,
                code,
                item_id,
                viewer_user=viewer,
            )
        except CommerceError as exc:
            if exc.code in {"GROUP_NOT_FOUND", "GROUP_ITEM_NOT_FOUND"}:
                http_code = status.HTTP_404_NOT_FOUND
            elif exc.code in {"GROUP_NOT_OPEN", "GROUP_EXPIRED"}:
                http_code = status.HTTP_409_CONFLICT
            else:
                http_code = status.HTTP_400_BAD_REQUEST
            return _group_error_response(http_code, exc.code, exc.message, exc.details)

    @application.post("/api/group-orders/{code}/place")
    def place_group_order_endpoint(
        code: str,
        payload: PlaceGroupOrderRequest | None = None,
        user: dict[str, Any] = Depends(_require_user),
        repo: Store = Depends(_resolve_store),
    ) -> Any:
        confirm_hv = payload.confirm_high_value if payload is not None else False
        try:
            return group_service.place_group_order(
                repo,
                user,
                code,
                confirm_high_value=confirm_hv,
            )
        except GuardrailError as exc:
            log_event(
                logger,
                logging.WARNING,
                "guardrail.rejected",
                f"Group order placement rejected: {exc.code}",
                source="group_orders.place",
                code=exc.code,
                group_code=code.strip().upper(),
                user_id=user["id"],
            )
            return _group_error_response(
                status.HTTP_400_BAD_REQUEST, exc.code, exc.message, exc.details
            )
        except CommerceError as exc:
            if exc.code == "FORBIDDEN":
                log_event(
                    logger,
                    logging.WARNING,
                    "guardrail.rejected",
                    "Non-host attempted to place group order",
                    source="group_orders.place",
                    code="FORBIDDEN",
                    group_code=code.strip().upper(),
                    user_id=user["id"],
                )
                http_code = status.HTTP_403_FORBIDDEN
            elif exc.code in {"GROUP_NOT_FOUND", "RESTAURANT_NOT_FOUND"}:
                http_code = status.HTTP_404_NOT_FOUND
            elif exc.code in {"GROUP_NOT_OPEN", "GROUP_EXPIRED"}:
                http_code = status.HTTP_409_CONFLICT
            else:
                http_code = status.HTTP_400_BAD_REQUEST
            return _group_error_response(http_code, exc.code, exc.message, exc.details)

    return application


app = create_app()
