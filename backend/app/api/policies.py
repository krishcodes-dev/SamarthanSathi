"""
Who may call a route (gameplan 7.1, ADR 0027). Every route declares exactly one of these three
policies as a dependency; tests/test_auth_policies.py fails on a route that declares none.

- `public`: anyone. A valid access token is read if sent (submit uses it), a bad one is ignored.
- `require_dispatcher`: a dispatcher or an admin. 401 without a valid token.
- `require_admin`: an admin. 401 without a valid token, 403 for a dispatcher.

The token is trusted until it expires: no database read. So a role change or a disabled account
takes effect at the user's next refresh, at most ACCESS_TOKEN_TTL later.
"""

from fastapi import Depends, HTTPException, Request, status

from app.core.config import get_settings
from app.models.user import Role
from app.services.auth import InvalidToken, Principal, decode_access_token

STAFF = frozenset({Role.DISPATCHER, Role.ADMIN})  # everyone with an account works the queue


def _bearer_token(request: Request) -> str | None:
    scheme, _, token = request.headers.get("authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return None
    return token.strip() or None


def unauthorized(detail: str = "Sign in to do this") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


async def public(request: Request) -> Principal | None:
    token = _bearer_token(request)
    if token is None:
        return None
    try:
        return decode_access_token(token, get_settings().jwt_secret)
    except InvalidToken:
        return None


async def signed_in(request: Request) -> Principal:
    token = _bearer_token(request)
    if token is None:
        raise unauthorized()
    try:
        return decode_access_token(token, get_settings().jwt_secret)
    except InvalidToken as error:
        raise unauthorized("Your session has expired or is invalid: sign in again") from error


def _require(roles: frozenset[Role], name: str):
    async def policy(principal: Principal = Depends(signed_in)) -> Principal:
        if principal.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail=f"This needs the {name} role"
            )
        return principal

    policy.__name__ = f"require_{name}"
    return policy


require_dispatcher = _require(STAFF, "dispatcher")
require_admin = _require(frozenset({Role.ADMIN}), "admin")

POLICIES = (public, require_dispatcher, require_admin)


async def same_origin(request: Request) -> None:
    """CSRF guard for the cookie-authenticated routes (refresh, logout): the browser's Origin
    header must be one of the dashboard's. SameSite=Lax already keeps the cookie off cross-site
    POSTs; this also refuses same-site but foreign origins."""
    if request.headers.get("origin") not in get_settings().CORS_ORIGINS:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Refused: this request didn't come from the dashboard (Origin header)",
        )
