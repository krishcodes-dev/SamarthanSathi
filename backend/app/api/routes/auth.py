"""
Sign-in (gameplan 7.1, ADR 0027): login, refresh, logout and who am I.

The access token comes back in the body; the refresh token goes in an HttpOnly cookie scoped to
these routes. Refresh rotates the token; presenting one that was already rotated revokes its whole
family. Refresh and logout are cookie-authenticated, so they check the Origin header (CSRF).
"""

import uuid

from fastapi import APIRouter, Cookie, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.policies import public, require_dispatcher, same_origin, unauthorized
from app.core.config import get_settings
from app.core.database import get_db
from app.core.rate_limit import login_email_limit, login_limit, logout_limit, refresh_limit
from app.models.user import RefreshToken, User
from app.schemas.auth import LoginRequest, TokenResponse, UserInfo
from app.services.auth import (
    ACCESS_TOKEN_TTL,
    DEMO_ACCOUNT_EMAILS,
    REFRESH_REUSE_GRACE,
    REFRESH_TOKEN_TTL,
    Principal,
    check_password,
    create_access_token,
    new_refresh_token,
    refresh_token_hash,
    utcnow,
)

router = APIRouter(prefix="/auth", tags=["Auth"])

REFRESH_COOKIE = "refresh_token"


def cookie_options() -> dict:
    """Host-only (no Domain), so only the API's own host gets it; Path limits it to these routes.
    SameSite=Lax works because the dashboard and the API are same-site (ADR 0022)."""
    settings = get_settings()
    return {
        "path": f"{settings.API_V1_PREFIX}/auth",
        "secure": settings.REFRESH_COOKIE_SECURE,
        "httponly": True,
        "samesite": "lax",
    }


def signed_out(detail: str) -> JSONResponse:
    """A 401 that also clears the cookie, so the browser stops sending a dead token."""
    response = JSONResponse(
        status_code=status.HTTP_401_UNAUTHORIZED,
        content={"detail": detail},
        headers={"WWW-Authenticate": "Bearer"},
    )
    response.delete_cookie(REFRESH_COOKIE, **cookie_options())
    return response


async def issue(
    db: AsyncSession, response: Response, user: User, family_id: uuid.UUID
) -> tuple[RefreshToken, TokenResponse]:
    """A new refresh token in the family (added, not committed) and the body to return."""
    now = utcnow()
    token = new_refresh_token()
    row = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        family_id=family_id,
        token_hash=refresh_token_hash(token),
        expires_at=now + REFRESH_TOKEN_TTL,
    )
    db.add(row)
    response.set_cookie(
        REFRESH_COOKIE,
        token,
        max_age=int(REFRESH_TOKEN_TTL.total_seconds()),
        **cookie_options(),
    )
    body = TokenResponse(
        access_token=create_access_token(user.id, user.role, get_settings().jwt_secret, now),
        expires_in=int(ACCESS_TOKEN_TTL.total_seconds()),
        user=UserInfo.model_validate(user),
    )
    return row, body


async def in_reuse_grace(db: AsyncSession, rotated: RefreshToken) -> bool:
    """A rotated token, rotated within REFRESH_REUSE_GRACE, whose family is still signed in (a
    logout or a detected reuse in between ends the grace too)."""
    if rotated.revoked_at is None or rotated.revoked_at <= utcnow() - REFRESH_REUSE_GRACE:
        return False
    live = await db.scalar(
        select(RefreshToken.id)
        .where(RefreshToken.family_id == rotated.family_id, RefreshToken.revoked_at.is_(None))
        .limit(1)
    )
    return live is not None


async def revoke_family(db: AsyncSession, family_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=func.now())
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Sign in with email and password",
    description="Returns an access token and sets the refresh cookie. 401 for a wrong email or "
    "password (the same answer for both), 403 for a disabled account.",
    dependencies=[Depends(public), Depends(login_limit)],
)
async def login(
    body: LoginRequest, response: Response, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    email = body.email.lower()
    # Failed attempts per account, checked before the verify, so the attempt after the limit
    # can't guess right either. The published demo accounts are exempt.
    limited = email not in DEMO_ACCOUNT_EMAILS
    if limited:
        login_email_limit.check(email)
    user = await db.scalar(select(User).where(func.lower(User.email) == email))
    # Always one verify, against a dummy hash for an unknown email: the timing doesn't say which
    # emails have accounts. On the hash pool: argon2 takes ~50 ms of CPU.
    matches = await check_password(user.password_hash if user else None, body.password)
    if user is None or not matches:
        if limited:
            login_email_limit.count(email)
        raise unauthorized("Wrong email or password")
    if user.disabled_at is not None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN, detail="This account is disabled"
        )
    _, token = await issue(db, response, user, family_id=uuid.uuid4())
    await db.commit()
    return token


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Swap the refresh cookie for a new access token",
    description="Rotates the refresh token. A token rotated more than 30 s ago revokes its whole "
    "family (reuse detection); within 30 s it gets a new pair in the family (two tabs). Needs an "
    "Origin header from the dashboard. With no cookie at all, 204 with no body: not signed in. "
    "An unknown, expired, revoked or reused token, or a disabled user, is a 401 that clears the "
    "cookie.",
    responses={
        status.HTTP_204_NO_CONTENT: {"description": "No refresh cookie: not signed in. No body."}
    },
    dependencies=[Depends(public), Depends(same_origin), Depends(refresh_limit)],
)
async def refresh(
    response: Response,
    db: AsyncSession = Depends(get_db),
    refresh_token: str | None = Cookie(None),
) -> TokenResponse | Response:
    # Every page asks on load, signed in or not (it also wakes the server): no cookie at all is the
    # plain answer "not signed in", not an error, and there is nothing to clear (ADR 0027).
    if not refresh_token:
        return Response(status_code=status.HTTP_204_NO_CONTENT)
    # Locked: two refreshes with the same token are taken one at a time, so only one rotates it.
    stored = await db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == refresh_token_hash(refresh_token))
        .with_for_update()
    )
    if stored is None:
        return signed_out("Not signed in")
    if stored.replaced_by is not None:
        # Already rotated. Within the grace window it's another tab that sent the same cookie:
        # give it a new pair in the family. After it, someone else has (or had) this token: end
        # every session it led to.
        if not await in_reuse_grace(db, stored):
            await revoke_family(db, stored.family_id)
            await db.commit()
            return signed_out("This sign-in was used twice, so it has been ended: sign in again")
    elif stored.revoked_at is not None or stored.expires_at <= utcnow():
        return signed_out("Your session has ended: sign in again")
    user = await db.get(User, stored.user_id)
    if user is None or user.disabled_at is not None:
        await revoke_family(db, stored.family_id)
        await db.commit()
        return signed_out("This account is disabled")

    new, token = await issue(db, response, user, family_id=stored.family_id)
    if stored.replaced_by is None:
        await db.flush()  # the new row exists before the old one points at it
        stored.revoked_at = utcnow()  # the rotation time, which the grace window counts from
        stored.replaced_by = new.id
    await db.commit()
    return token


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Sign out",
    description="Revokes the refresh token's family and clears the cookie. Needs an Origin header "
    "from the dashboard. 204 even when not signed in.",
    dependencies=[Depends(public), Depends(same_origin), Depends(logout_limit)],
)
async def logout(
    db: AsyncSession = Depends(get_db), refresh_token: str | None = Cookie(None)
) -> Response:
    if refresh_token:
        stored = await db.scalar(
            select(RefreshToken).where(RefreshToken.token_hash == refresh_token_hash(refresh_token))
        )
        if stored is not None:
            await revoke_family(db, stored.family_id)
            await db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    response.delete_cookie(REFRESH_COOKIE, **cookie_options())
    return response


@router.get("/me", response_model=UserInfo, summary="The signed-in user")
async def me(
    principal: Principal = Depends(require_dispatcher), db: AsyncSession = Depends(get_db)
) -> User:
    user = await db.get(User, principal.id)
    if user is None or user.disabled_at is not None:
        raise unauthorized("This account no longer exists or is disabled")
    return user
