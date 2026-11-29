"""Context-local access to the active HTTP request identifier."""

from __future__ import annotations

from contextvars import ContextVar, Token

_current_request_id: ContextVar[str | None] = ContextVar(
    "dr_saadat_request_id",
    default=None,
)


def get_current_request_id() -> str | None:
    """Return the request identifier active in this execution context."""

    return _current_request_id.get()


def set_current_request_id(request_id: str) -> Token[str | None]:
    """Set the active request identifier and return its reset token."""

    return _current_request_id.set(request_id)


def reset_current_request_id(token: Token[str | None]) -> None:
    """Restore the request identifier that was active before the current scope."""

    _current_request_id.reset(token)
