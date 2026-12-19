"""API key authentication, RBAC scope dependencies, and customer ownership guards."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import Depends, Security
from fastapi.security import APIKeyHeader, HTTPAuthorizationCredentials, HTTPBearer

from api.dependencies import get_db
from api.errors import AuthenticationError, AuthorizationError
from config import SETTINGS
from db.database import SupportDatabase

ROLE_SCOPES: dict[str, frozenset[str]] = {
    "customer": frozenset(
        {
            "chat:write",
            "customers:read",
            "conversations:read",
            "surveys:write",
            "proactive:read",
            "stream:read",
        }
    ),
    "agent": frozenset(
        {
            "chat:write",
            "customers:read",
            "conversations:read",
            "surveys:write",
            "proactive:read",
            "proactive:write",
            "handoffs:read",
            "handoffs:write",
            "kb:read",
            "stream:read",
        }
    ),
    "admin": frozenset(
        {
            "chat:write",
            "customers:read",
            "customers:write",
            "conversations:read",
            "surveys:write",
            "proactive:read",
            "proactive:write",
            "handoffs:read",
            "handoffs:write",
            "kb:read",
            "kb:write",
            "analytics:read",
            "settings:read",
            "settings:write",
            "model:retrain",
            "jobs:read",
            "webhooks:read",
            "webhooks:write",
            "keys:read",
            "keys:write",
            "demo:reset",
            "stream:read",
        }
    ),
}


@dataclass(frozen=True)
class Principal:
    key_id: str
    name: str
    role: str
    scopes: frozenset[str]
    customer_id: str | None = None


api_key_header = APIKeyHeader(
    name="X-API-Key",
    scheme_name="ApiKeyAuth",
    auto_error=False,
    description="API key passed in the X-API-Key request header.",
)
bearer_scheme = HTTPBearer(
    scheme_name="BearerAuth",
    auto_error=False,
    description="API key passed as Authorization: Bearer <key>.",
)


def get_current_principal(
    x_api_key: str | None = Security(api_key_header),
    bearer: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    db: SupportDatabase = Depends(get_db),
) -> Principal:
    """Authenticate an incoming caller from X-API-Key or Authorization Bearer token."""
    raw_key = (x_api_key or (bearer.credentials if bearer else "")).strip()
    if not raw_key:
        raise AuthenticationError("Missing API key")

    record = db.authenticate_api_key(raw_key, pepper=SETTINGS.api_key_pepper)
    if record is None:
        raise AuthenticationError("Invalid or revoked API key")

    scopes = frozenset(record["scopes"]) or ROLE_SCOPES.get(record["role"], frozenset())
    return Principal(
        key_id=record["key_id"],
        name=record["name"],
        role=record["role"],
        scopes=scopes,
        customer_id=record["customer_id"],
    )


def require_scope(
    *required_scopes: str,
    allowed_roles: tuple[str, ...] | None = None,
) -> Callable[[Principal], Principal]:
    """Create a FastAPI Security dependency enforcing role and scope authorization."""

    def _dependency(principal: Principal = Security(get_current_principal)) -> Principal:
        if allowed_roles is not None and principal.role not in allowed_roles:
            raise AuthorizationError("Role is not permitted for this operation")
        missing = [scope for scope in required_scopes if scope not in principal.scopes]
        if missing:
            raise AuthorizationError(f"Missing required scope(s): {', '.join(missing)}")
        return principal

    return _dependency


def assert_customer_access(principal: Principal, target_customer_id: str) -> None:
    """Enforce customer-level tenant isolation for customer-scoped API keys."""
    if principal.role == "customer" and principal.customer_id != target_customer_id:
        raise AuthorizationError("Access denied for this customer resource")
