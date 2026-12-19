from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any, ClassVar

_correlation_id_ctx: ContextVar[str | None] = ContextVar("correlation_id", default=None)

_SENSITIVE_KEYS = {
    "authorization",
    "cookie",
    "set-cookie",
    "x-csrf-token",
    "csrf_token",
    "password",
    "passwd",
    "secret",
    "token",
    "api_key",
    "apikey",
    "x-goog-api-key",
    "llm_api_key",
    "mcp_auth_token",
    "mcp_token",
    "dev_mcp_token",
    "approval_signing_secret",
    "dev_approval_signing_secret",
    "session_signing_secret",
    "dev_session_signing_secret",
    "approval_proof",
    "x-reviewer-token",
    "x-mcp-token",
    "private_key",
    "oidc_jwt_secret",
    "dev_reviewer_tokens",
}

_BEARER_RE = re.compile(r"(Bearer\s+)[A-Za-z0-9\-._~+/]+=*", re.IGNORECASE)
_EMAIL_RE = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*@([A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_SECRET_ASSIGN_RE = re.compile(
    r"((?:api_key|x-goog-api-key|token|secret|password|approval_proof|agentcore_customer_session|agentcore_reviewer_session|agentcore_csrf)\s*[=:]\s*)([^\s,;'\"]+)",
    re.IGNORECASE,
)


def set_correlation_id(correlation_id: str | None) -> None:
    """Bind the active request/workflow correlation ID to the current async/thread context."""
    _correlation_id_ctx.set(correlation_id)


def get_correlation_id() -> str | None:
    """Return the active correlation ID for the current execution context, if any."""
    return _correlation_id_ctx.get()


def redact_sensitive_text(text: str) -> str:
    """Mask bearer tokens, inline credentials, and email local-parts in log text."""
    masked = _BEARER_RE.sub(r"\1[REDACTED]", text)
    masked = _SECRET_ASSIGN_RE.sub(r"\1[REDACTED]", masked)
    masked = _EMAIL_RE.sub(r"\1***@\2", masked)
    return masked


def redact_sensitive_data(value: Any) -> Any:
    """Recursively redact sensitive dictionary keys, tokens, and PII for safe structured logs."""
    if isinstance(value, dict):
        sanitized: dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            lowered = key_str.lower()
            if lowered in _SENSITIVE_KEYS or any(
                s in lowered
                for s in ("secret", "password", "token", "api_key", "proof", "cookie", "csrf")
            ):
                sanitized[key_str] = "[REDACTED]"
            else:
                sanitized[key_str] = redact_sensitive_data(v)
        return sanitized
    if isinstance(value, list):
        return [redact_sensitive_data(item) for item in value]
    if isinstance(value, tuple):
        return [redact_sensitive_data(item) for item in value]
    if isinstance(value, str):
        return redact_sensitive_text(value)
    return value


class JsonLogFormatter(logging.Formatter):
    """Structured JSON formatter that enforces correlation IDs and secret/PII redaction."""

    _RESERVED: ClassVar[set[str]] = {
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
    }

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": getattr(record, "correlation_id", None) or get_correlation_id(),
            "message": redact_sensitive_text(record.getMessage()),
        }
        extra_fields = {
            k: redact_sensitive_data(v)
            for k, v in record.__dict__.items()
            if k not in self._RESERVED and not k.startswith("_") and k != "correlation_id"
        }
        if extra_fields:
            payload["fields"] = extra_fields
        if record.exc_info:
            payload["exception"] = redact_sensitive_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: int = logging.INFO) -> logging.Logger:
    """Configure root AgentCore structured JSON logger without duplicating handlers."""
    logger = logging.getLogger("agentcore")
    logger.setLevel(level)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        logger.addHandler(handler)
    logger.propagate = False
    return logger


def get_logger(name: str) -> logging.Logger:
    """Return a namespaced child logger under the structured AgentCore root logger."""
    configure_logging()
    return logging.getLogger(name)
