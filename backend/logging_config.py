"""Lightweight structured JSON logging with request_id and secret redaction.

Writes single-line JSON logs to both stdout (for Render Logs) and a rotating
local file `logs/app.log` (max 5 MB, 2 backups).
"""

from __future__ import annotations

import json
import logging
import os
import re
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from backend.config import BASE_DIR, GEMINI_API_KEY, JWT_SECRET

REDACTED = "[REDACTED]"
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "app.log"
MAX_LOG_BYTES = 5 * 1024 * 1024
BACKUP_COUNT = 2

request_id_var: ContextVar[str] = ContextVar("request_id", default="")

_SENSITIVE_KEY_RE = re.compile(
    r"(?:^|_)(?:"
    r"authorization|auth|password|passwd|password_hash|secret|jwt|jwt_secret|"
    r"token|access_token|refresh_token|bearer|api_key|gemini_api_key|"
    r"cookie|set_cookie|x_api_key"
    r")(?:$|_)",
    re.IGNORECASE,
)
_BEARER_VALUE_RE = re.compile(r"\bBearer\s+[A-Za-z0-9._\-+/=]+\b", re.IGNORECASE)
_JWT_VALUE_RE = re.compile(r"\beyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+\b")
_SECRET_ASSIGN_RE = re.compile(
    r"(?i)\b(authorization|password|passwd|gemini_api_key|api_key|jwt_secret|token)\s*([:=])\s*['\"]?([^\s,'\";}]+)"
)
_GOOGLE_API_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z_\-]{16,}\b")

_STANDARD_RECORD_ATTRS: frozenset[str] = frozenset(
    {
        "args",
        "asctime",
        "created",
        "exc_info",
        "exc_text",
        "filename",
        "funcName",
        "levelname",
        "levelno",
        "lineno",
        "module",
        "msecs",
        "message",
        "msg",
        "name",
        "pathname",
        "process",
        "processName",
        "relativeCreated",
        "stack_info",
        "thread",
        "threadName",
        "taskName",
        "event",
        "fields",
    }
)

_HANDLER_MARKER = "_twiggy_structured_handler"


def _secret_literals() -> tuple[str, ...]:
    candidates = [
        GEMINI_API_KEY,
        os.getenv("GEMINI_API_KEY", ""),
        JWT_SECRET if JWT_SECRET and JWT_SECRET != "dev-only-insecure-secret-change-me" else "",
        os.getenv("JWT_SECRET", ""),
    ]
    return tuple({c for c in candidates if c and len(c) >= 6})


def sanitize_string(value: str) -> str:
    """Redact bearer tokens, JWTs, API keys, and configured secret literals."""
    if not value:
        return value
    cleaned = _BEARER_VALUE_RE.sub(f"Bearer {REDACTED}", value)
    cleaned = _JWT_VALUE_RE.sub(REDACTED, cleaned)
    cleaned = _GOOGLE_API_KEY_RE.sub(REDACTED, cleaned)
    cleaned = _SECRET_ASSIGN_RE.sub(lambda m: f"{m.group(1)}{m.group(2)}{REDACTED}", cleaned)
    for literal in _secret_literals():
        if literal in cleaned:
            cleaned = cleaned.replace(literal, REDACTED)
    return cleaned


def is_sensitive_key(key: str) -> bool:
    """Return True if a mapping key represents a secret, credential, or auth header."""
    normalized = key.replace("-", "_").strip()
    return bool(_SENSITIVE_KEY_RE.search(normalized))


def redact_value(value: Any, *, key: str | None = None, _depth: int = 0) -> Any:
    """Recursively redact sensitive keys and token/secret patterns."""
    if key is not None and is_sensitive_key(key):
        return REDACTED
    if _depth > 6:
        return str(value)[:200]
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        return sanitize_string(value)
    if isinstance(value, dict):
        return {
            str(k): redact_value(v, key=str(k), _depth=_depth + 1)
            for k, v in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [redact_value(item, _depth=_depth + 1) for item in value]
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=UTC)
        return dt.astimezone(UTC).isoformat()
    return sanitize_string(str(value))


class RedactingJsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON with request_id and secret redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
        }

        req_id = request_id_var.get()
        if req_id:
            payload["request_id"] = req_id

        event = getattr(record, "event", None)
        if event:
            payload["event"] = str(event)

        message = record.getMessage()
        if message:
            payload["message"] = sanitize_string(message)

        extra_fields = getattr(record, "fields", None)
        if isinstance(extra_fields, dict):
            for k, v in extra_fields.items():
                payload[str(k)] = redact_value(v, key=str(k))

        for attr, val in record.__dict__.items():
            if attr in _STANDARD_RECORD_ATTRS or attr.startswith("_"):
                continue
            payload[attr] = redact_value(val, key=attr)

        if record.exc_info:
            payload["exception"] = sanitize_string(self.formatException(record.exc_info))

        return json.dumps(payload, ensure_ascii=False, default=str)


def _has_twiggy_handler(logger: logging.Logger, kind: str) -> bool:
    return any(getattr(h, _HANDLER_MARKER, None) == kind for h in logger.handlers)


def configure_logging(
    *,
    log_file: Path | None = None,
    level: str | None = None,
) -> logging.Logger:
    """Configure structured JSON logging on the `twiggy` logger hierarchy.

    Attaches a stdout handler and a rotating file handler (`logs/app.log`,
    5 MB max, 2 backups) idempotently.
    """
    target_logger = logging.getLogger("twiggy")
    resolved_level_name = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    resolved_level = getattr(logging, resolved_level_name, logging.INFO)
    target_logger.setLevel(resolved_level)
    target_logger.propagate = False

    formatter = RedactingJsonFormatter()

    if not _has_twiggy_handler(target_logger, "stdout"):
        stdout_handler = logging.StreamHandler(sys.stdout)
        stdout_handler.setFormatter(formatter)
        stdout_handler.setLevel(resolved_level)
        setattr(stdout_handler, _HANDLER_MARKER, "stdout")
        target_logger.addHandler(stdout_handler)

    resolved_file = log_file or LOG_FILE
    if not _has_twiggy_handler(target_logger, "file"):
        try:
            resolved_file.parent.mkdir(parents=True, exist_ok=True)
            file_handler = RotatingFileHandler(
                resolved_file,
                maxBytes=MAX_LOG_BYTES,
                backupCount=BACKUP_COUNT,
                encoding="utf-8",
            )
            file_handler.setFormatter(formatter)
            file_handler.setLevel(resolved_level)
            setattr(file_handler, _HANDLER_MARKER, "file")
            target_logger.addHandler(file_handler)
        except OSError as exc:
            target_logger.warning(
                "File logging unavailable (%s); continuing with stdout only: %s",
                resolved_file,
                exc,
                extra={"event": "logging.file_disabled"},
            )

    return target_logger


def get_logger(name: str) -> logging.Logger:
    """Return a child logger under the `twiggy` namespace."""
    clean = name.removeprefix("twiggy.").strip(".")
    return logging.getLogger(f"twiggy.{clean}" if clean else "twiggy")


def log_event(
    logger: logging.Logger,
    level: int,
    event: str,
    message: str = "",
    **fields: Any,
) -> None:
    """Emit a structured log record with redacted event fields."""
    logger.log(
        level,
        message or event,
        extra={"event": event, "fields": redact_value(fields)},
    )
