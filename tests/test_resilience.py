"""Unit tests for pure ASGI logging middleware and MCP ExceptionGroup unwrapping."""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import asynccontextmanager
from typing import Any

import httpx
import pytest
from google.genai import types
from starlette.middleware.base import BaseHTTPMiddleware

from backend.agent import genie
from backend.agent.genie import LLMResponse, stream_chat_turn, unwrap_exception_group
from backend.api.main import StructuredLoggingMiddleware, create_app
from backend.db.store import InMemoryStore
from backend.logging_config import request_id_var


def _make_store_and_user() -> tuple[InMemoryStore, dict[str, Any]]:
    store = InMemoryStore(restaurants=[], dishes=[])
    user = store.create_user(
        {
            "id": "usr-res-1",
            "email": "resilience@test.local",
            "password_hash": None,
            "name": "Tester",
            "diet": "veg",
            "allergens": [],
            "city": "Bengaluru",
            "address": "MG Road, Bengaluru",
            "lat": 12.9716,
            "lng": 77.5946,
            "default_budget": 500,
            "is_eval": False,
        }
    )
    return store, user


def test_app_uses_pure_asgi_middleware_not_base_http_middleware() -> None:
    app = create_app(store=InMemoryStore())
    cls_list = [m.cls for m in app.user_middleware]
    assert StructuredLoggingMiddleware in cls_list
    assert all(not issubclass(cls, BaseHTTPMiddleware) for cls in cls_list)


def test_pure_asgi_middleware_preserves_valid_request_id_and_logs(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def _run() -> None:
        async def ok_app(scope: Any, receive: Any, send: Any) -> None:
            assert request_id_var.get() == "req-abc_123.4"
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"content-type", b"application/json")],
                }
            )
            await send({"type": "http.response.body", "body": b'{"ok":true}'})

        mw = StructuredLoggingMiddleware(ok_app)
        sent: list[dict[str, Any]] = []

        async def send(msg: dict[str, Any]) -> None:
            sent.append(msg)

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        scope = {
            "type": "http",
            "method": "GET",
            "path": "/health",
            "headers": [(b"x-request-id", b"req-abc_123.4")],
        }
        with caplog.at_level(logging.INFO, logger="twiggy.api"):
            await mw(scope, receive, send)

        assert request_id_var.get() == ""
        start_headers = dict(sent[0]["headers"])
        assert start_headers[b"x-request-id"] == b"req-abc_123.4"

        events = [r for r in caplog.records if getattr(r, "event", None) == "http.request"]
        assert len(events) == 1
        fields = events[0].fields  # type: ignore[attr-defined]
        assert fields["method"] == "GET"
        assert fields["path"] == "/health"
        assert fields["status_code"] == 200
        assert isinstance(fields["duration_ms"], float)

    asyncio.run(_run())


def test_pure_asgi_middleware_replaces_invalid_request_id() -> None:
    async def _run() -> None:
        captured_ids: list[str] = []

        async def ok_app(scope: Any, receive: Any, send: Any) -> None:
            captured_ids.append(request_id_var.get())
            await send({"type": "http.response.start", "status": 204, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        mw = StructuredLoggingMiddleware(ok_app)
        sent: list[dict[str, Any]] = []

        async def send(msg: dict[str, Any]) -> None:
            sent.append(msg)

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/mcp",
            "headers": [(b"x-request-id", b"invalid id with spaces!")],
        }
        await mw(scope, receive, send)

        assert len(captured_ids) == 1
        generated = captured_ids[0]
        assert len(generated) == 12
        start_headers = dict(sent[0]["headers"])
        assert start_headers[b"x-request-id"] == generated.encode("latin-1")
        assert request_id_var.get() == ""

    asyncio.run(_run())


def test_pure_asgi_middleware_handles_exception_before_response_start(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def _run() -> None:
        async def boom_app(scope: Any, receive: Any, send: Any) -> None:
            raise RuntimeError("boom before start")

        mw = StructuredLoggingMiddleware(boom_app)
        sent: list[dict[str, Any]] = []

        async def send(msg: dict[str, Any]) -> None:
            sent.append(msg)

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/boom",
            "headers": [(b"x-request-id", b"err-req-1")],
        }
        with caplog.at_level(logging.ERROR, logger="twiggy.api"):
            await mw(scope, receive, send)

        assert request_id_var.get() == ""
        assert sent[0]["status"] == 500
        assert dict(sent[0]["headers"])[b"x-request-id"] == b"err-req-1"
        body = json.loads(sent[1]["body"].decode("utf-8"))
        assert body == {"detail": "Internal server error.", "request_id": "err-req-1"}

        events = [r for r in caplog.records if getattr(r, "event", None) == "http.exception"]
        assert len(events) == 1
        assert events[0].fields["error_type"] == "RuntimeError"  # type: ignore[attr-defined]

    asyncio.run(_run())


def test_pure_asgi_middleware_reraises_exception_after_response_start(
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def _run() -> None:
        async def streaming_boom_app(scope: Any, receive: Any, send: Any) -> None:
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"content-type", b"text/event-stream")],
                }
            )
            await send(
                {
                    "type": "http.response.body",
                    "body": b"event: ping\n\n",
                    "more_body": True,
                }
            )
            raise ConnectionResetError("client disconnected")

        mw = StructuredLoggingMiddleware(streaming_boom_app)
        sent: list[dict[str, Any]] = []

        async def send(msg: dict[str, Any]) -> None:
            sent.append(msg)

        async def receive() -> dict[str, Any]:
            return {"type": "http.request", "body": b"", "more_body": False}

        scope = {
            "type": "http",
            "method": "POST",
            "path": "/mcp",
            "headers": [(b"x-request-id", b"stream-req-1")],
        }
        with caplog.at_level(logging.ERROR, logger="twiggy.api"):
            with pytest.raises(ConnectionResetError, match="client disconnected"):
                await mw(scope, receive, send)

        assert request_id_var.get() == ""
        start_messages = [m for m in sent if m["type"] == "http.response.start"]
        assert len(start_messages) == 1
        assert dict(start_messages[0]["headers"])[b"x-request-id"] == b"stream-req-1"

        events = [r for r in caplog.records if getattr(r, "event", None) == "http.exception"]
        assert len(events) == 1
        assert events[0].fields["error_type"] == "ConnectionResetError"  # type: ignore[attr-defined]

    asyncio.run(_run())


def test_pure_asgi_middleware_passthrough_non_http_scope() -> None:
    async def _run() -> None:
        called_with: list[str] = []

        async def ws_app(scope: Any, receive: Any, send: Any) -> None:
            called_with.append(scope["type"])

        mw = StructuredLoggingMiddleware(ws_app)

        async def noop(*_args: Any) -> Any:
            return None

        await mw({"type": "lifespan"}, noop, noop)
        await mw({"type": "websocket"}, noop, noop)
        assert called_with == ["lifespan", "websocket"]

    asyncio.run(_run())


def test_app_middleware_sets_request_id_via_asgi_transport() -> None:
    async def _run() -> None:
        app = create_app(store=InMemoryStore())
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://testserver",
        ) as client:
            resp = await client.get("/health", headers={"X-Request-ID": "trace-42"})
        assert resp.status_code == 200
        assert resp.headers["X-Request-ID"] == "trace-42"

    asyncio.run(_run())


def test_unwrap_exception_group_variants() -> None:
    plain = ValueError("plain")
    assert unwrap_exception_group(plain) is plain

    single = ExceptionGroup("tg", [KeyError("missing")])
    assert isinstance(unwrap_exception_group(single), KeyError)

    nested = BaseExceptionGroup(
        "outer",
        [
            asyncio.CancelledError(),
            ExceptionGroup("inner", [ConnectionResetError("shutdown")]),
        ],
    )
    root = unwrap_exception_group(nested)
    assert isinstance(root, ConnectionResetError)
    assert str(root) == "shutdown"

    only_cancel = BaseExceptionGroup("cancel-only", [asyncio.CancelledError()])
    assert isinstance(unwrap_exception_group(only_cancel), asyncio.CancelledError)


def test_stream_chat_turn_unwraps_exception_group_and_emits_error_tool_result(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    async def _run() -> None:
        store, user = _make_store_and_user()

        class _FakeTool:
            name = "add_to_cart"
            description = "Add a dish"
            input_schema = {"type": "object", "properties": {"dish_id": {"type": "string"}}}

        class _FakeListed:
            tools = [_FakeTool()]

        class _FakeMCPSession:
            async def list_tools(self) -> Any:
                return _FakeListed()

            async def call_tool(self, name: str, args: dict[str, Any]) -> Any:
                raise BaseExceptionGroup(
                    "unhandled errors in a TaskGroup",
                    [
                        asyncio.CancelledError(),
                        ExceptionGroup("sub", [ConnectionResetError("Render shutdown")]),
                    ],
                )

        @asynccontextmanager
        async def _fake_open_mcp_session(**_kwargs: Any) -> Any:
            yield _FakeMCPSession()

        monkeypatch.setattr(genie, "_open_mcp_session", _fake_open_mcp_session)

        def _fake_llm(*_args: Any) -> LLMResponse:
            return LLMResponse(
                parts=[
                    types.Part(
                        function_call=types.FunctionCall(
                            name="add_to_cart",
                            args={"dish_id": "D0001", "quantity": 1},
                        )
                    )
                ]
            )

        events: list[tuple[str, dict[str, Any]]] = []
        with caplog.at_level(logging.ERROR, logger="twiggy.agent"):
            with pytest.raises(ConnectionResetError, match="Render shutdown"):
                async for ev_name, payload in stream_chat_turn(
                    store=store,
                    user=user,
                    message="add dosa",
                    llm_caller=_fake_llm,
                ):
                    events.append((ev_name, payload))

        assert [name for name, _ in events] == ["tool_call", "tool_result"]
        assert events[0][1] == {"name": "add_to_cart", "args": {"dish_id": "D0001", "quantity": 1}}

        res = events[1][1]
        assert res["name"] == "add_to_cart"
        assert res["is_error"] is True
        assert res["blocked_by_gate"] is False
        assert res["result"]["ok"] is False
        assert res["result"]["error"]["code"] == "ConnectionResetError"
        assert "Render shutdown" in res["result"]["error"]["message"]

        err_logs = [r for r in caplog.records if getattr(r, "event", None) == "agent.mcp_error"]
        assert len(err_logs) == 1
        fields = err_logs[0].fields  # type: ignore[attr-defined]
        assert fields["error_type"] == "ConnectionResetError"
        assert fields["in_flight_tool"] == "add_to_cart"
        assert fields["group_leaf_types"] == ["CancelledError", "ConnectionResetError"]

    asyncio.run(_run())


def test_stream_chat_turn_unwraps_session_open_exception_group_without_tool_result(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def _run() -> None:
        store, user = _make_store_and_user()

        @asynccontextmanager
        async def _failing_open_mcp_session(**_kwargs: Any) -> Any:
            raise ExceptionGroup("task group", [RuntimeError("mcp connect failed")])
            yield  # pragma: no cover

        monkeypatch.setattr(genie, "_open_mcp_session", _failing_open_mcp_session)

        events: list[tuple[str, dict[str, Any]]] = []
        with pytest.raises(RuntimeError, match="mcp connect failed"):
            async for ev_name, payload in stream_chat_turn(
                store=store,
                user=user,
                message="hi",
                llm_caller=lambda *_args: LLMResponse(parts=[]),
            ):
                events.append((ev_name, payload))

        assert events == []

    asyncio.run(_run())
