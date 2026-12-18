"""Domain exception hierarchy and global FastAPI exception handlers."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from api.middleware import PayloadTooLargeError, get_request_id
from db.database import DatabaseConflictError

logger = logging.getLogger("resolveai.api")

_HTTP_STATUS_CODES: dict[int, str] = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    405: "METHOD_NOT_ALLOWED",
    409: "CONFLICT",
    413: "PAYLOAD_TOO_LARGE",
    429: "TOO_MANY_REQUESTS",
}


class DomainError(Exception):
    """Base domain exception translated into a standard ErrorEnvelope HTTP response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 400,
        code: str = "DOMAIN_ERROR",
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.code = code
        self.details = details
        self.headers = headers


class AuthenticationError(DomainError):
    """Raised when an API key is missing, invalid, inactive, or revoked."""

    def __init__(
        self,
        message: str = "Invalid or missing API key",
        *,
        details: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        merged_headers = {"WWW-Authenticate": "ApiKey, Bearer", **(headers or {})}
        super().__init__(
            message,
            status_code=401,
            code="UNAUTHORIZED",
            details=details,
            headers=merged_headers,
        )


class EntityNotFoundError(DomainError):
    """Raised when a requested domain entity does not exist."""

    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message, status_code=404, code="ENTITY_NOT_FOUND", details=details)


class DomainValidationError(DomainError):
    """Raised when domain-level business validation fails."""

    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message, status_code=400, code="DOMAIN_VALIDATION_ERROR", details=details)


class AuthorizationError(DomainError):
    """Raised when a caller lacks authorization for a protected action."""

    def __init__(self, message: str = "Forbidden", *, details: Any = None) -> None:
        super().__init__(message, status_code=403, code="FORBIDDEN", details=details)


class DomainConflictError(DomainError):
    """Raised when a resource state or uniqueness constraint conflicts."""

    def __init__(self, message: str, *, details: Any = None) -> None:
        super().__init__(message, status_code=409, code="CONFLICT", details=details)


class RateLimitExceededError(DomainError):
    """Raised when a caller exceeds a configured request rate budget."""

    def __init__(
        self,
        *,
        retry_after: int = 1,
        message: str = "Rate limit exceeded. Retry later.",
        details: Any = None,
    ) -> None:
        effective_retry_after = max(1, int(retry_after))
        effective_details = (
            details
            if details is not None
            else {"retry_after_seconds": effective_retry_after}
        )
        super().__init__(
            message,
            status_code=429,
            code="TOO_MANY_REQUESTS",
            details=effective_details,
            headers={"Retry-After": str(effective_retry_after)},
        )


def build_error_payload(
    request: Request,
    *,
    code: str,
    message: str,
    details: Any = None,
) -> dict[str, Any]:
    """Build the uniform ErrorEnvelope dictionary with correlation request_id."""
    rid = getattr(request.state, "request_id", None) or get_request_id()
    return {
        "error": {
            "code": code,
            "message": message,
            "details": details,
            "request_id": rid,
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    """Register global exception handlers returning uniform ErrorEnvelope responses."""

    @app.exception_handler(DomainError)
    async def handle_domain_error(request: Request, exc: DomainError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(
                request,
                code=exc.code,
                message=exc.message,
                details=exc.details,
            ),
            headers=exc.headers,
        )

    @app.exception_handler(DatabaseConflictError)
    async def handle_database_conflict(
        request: Request, exc: DatabaseConflictError
    ) -> JSONResponse:
        return JSONResponse(
            status_code=409,
            content=build_error_payload(
                request,
                code="CONFLICT",
                message=str(exc),
                details=None,
            ),
        )

    @app.exception_handler(PayloadTooLargeError)
    async def handle_payload_too_large(request: Request, exc: PayloadTooLargeError) -> JSONResponse:
        return JSONResponse(
            status_code=413,
            content=build_error_payload(
                request,
                code="PAYLOAD_TOO_LARGE",
                message=str(exc),
                details={"max_bytes": exc.max_bytes},
            ),
        )

    @app.exception_handler(StarletteHTTPException)
    async def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _HTTP_STATUS_CODES.get(exc.status_code, f"HTTP_{exc.status_code}")
        message = str(exc.detail) if exc.detail else "HTTP request error"
        return JSONResponse(
            status_code=exc.status_code,
            content=build_error_payload(
                request,
                code=code,
                message=message,
                details=None,
            ),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        sanitized_details = [
            {
                "loc": list(err["loc"]),
                "message": str(err["msg"]),
                "type": str(err["type"]),
            }
            for err in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=build_error_payload(
                request,
                code="REQUEST_VALIDATION_ERROR",
                message="Request validation failed",
                details=sanitized_details,
            ),
        )

    @app.exception_handler(Exception)
    async def handle_unhandled_exception(request: Request, exc: Exception) -> JSONResponse:
        rid = getattr(request.state, "request_id", None) or get_request_id()
        logger.exception("Unhandled exception [request_id=%s]", rid)
        return JSONResponse(
            status_code=500,
            content=build_error_payload(
                request,
                code="INTERNAL_SERVER_ERROR",
                message="An unexpected internal error occurred",
                details=None,
            ),
            headers={"X-Request-ID": rid},
        )
