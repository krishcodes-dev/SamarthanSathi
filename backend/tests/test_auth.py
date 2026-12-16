"""
Sign-in (gameplan 7.1, ADR 0027): login, tokens, refresh rotation and reuse detection, logout, the
cookie's attributes and the Origin check.
"""

import asyncio
import threading
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
from sqlalchemy import select, update

from app.api.routes import auth as auth_routes
from app.core.config import get_settings
from app.core.rate_limit import LOGIN_PER_EMAIL_PER_MINUTE, LOGIN_PER_MINUTE
from app.models.user import RefreshToken, Role, User
from app.services import auth as auth_service
from app.services.auth import (
    ACCESS_TOKEN_TTL,
    ARGON2_MEMORY_KIB,
    DEMO_ACCOUNT_EMAILS,
    HASH_THREADS,
    REFRESH_REUSE_GRACE,
    REFRESH_TOKEN_TTL,
    check_password,
    create_access_token,
    decode_access_token,
    hash_password,
    verify_password,
)
from seed_resources import DEMO_ACCOUNTS
from tests.conftest import TEST_JWT_SECRET

API = "/api/v1"
ORIGIN = {"Origin": "http://localhost:5173"}  # in the default CORS_ORIGINS
PASSWORD = "correct horse battery staple"  # pragma: allowlist secret
WRONG = "not the password"  # pragma: allowlist secret
# Hashed once: argon2 is slow on purpose.
PASSWORD_HASH = hash_password(PASSWORD)


async def make_user(db_session, email="ana@example.org", role=Role.DISPATCHER, **extra) -> User:
    user = User(id=uuid.uuid4(), email=email, password_hash=PASSWORD_HASH, role=role, **extra)
    db_session.add(user)
    await db_session.commit()
    return user


async def login(client, email="ana@example.org", password=PASSWORD):
    return await client.post(f"{API}/auth/login", json={"email": email, "password": password})


def refresh_cookie(response) -> str:
    """The refresh token a response set. Sent back by hand below: httpx's jar keeps a Secure
    cookie off http://test, as a browser would."""
    return response.cookies[auth_routes.REFRESH_COOKIE]


async def refresh(client, token: str | None, origin=ORIGIN):
    cookie = {"Cookie": f"{auth_routes.REFRESH_COOKIE}={token}"} if token else {}
    return await client.post(f"{API}/auth/refresh", headers={**origin, **cookie})


# ----- passwords -----


def test_passwords_are_argon2id_at_owasp_minimum_parameters():
    assert PASSWORD_HASH.startswith(f"$argon2id$v=19$m={ARGON2_MEMORY_KIB},t=2,p=1$")
    assert ARGON2_MEMORY_KIB == 19 * 1024
    assert verify_password(PASSWORD_HASH, PASSWORD)
    assert not verify_password(PASSWORD_HASH, "wrong")
    assert not verify_password(None, PASSWORD)  # an unknown email never matches
    assert not verify_password("not a hash", PASSWORD)


async def test_passwords_are_checked_on_the_hash_pool_two_at_a_time(monkeypatch):
    """More simultaneous logins than the pool: they all run on its 2 threads, 2 at a time, so
    argon2's memory is only ever in those threads (ADR 0027)."""
    running, peak, threads, lock = [0], [0], set(), threading.Lock()
    # Each verify waits for a second one to be running beside it: two at once is then certain,
    # not a matter of how fast the threads start. A pool of one would time out here.
    pair = threading.Barrier(HASH_THREADS, timeout=30)

    class SlowHasher:
        def verify(self, stored: str, password: str) -> bool:
            with lock:
                running[0] += 1
                peak[0] = max(peak[0], running[0])
                threads.add(threading.current_thread().name)
            pair.wait()
            with lock:
                running[0] -= 1
            return True

    monkeypatch.setattr(auth_service, "_hasher", SlowHasher())
    results = await asyncio.gather(*(check_password("stored", "x") for _ in range(6)))
    assert results == [True] * 6
    assert HASH_THREADS == 2 and peak[0] == HASH_THREADS
    assert len(threads) <= HASH_THREADS
    assert all(name.startswith("argon2") for name in threads), threads


# ----- login -----


async def test_login_returns_an_access_token_and_sets_the_refresh_cookie(anon_client, db_session):
    user = await make_user(db_session)
    response = await login(anon_client)
    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {"id": str(user.id), "email": user.email, "role": "dispatcher"}
    assert body["token_type"] == "bearer" and body["expires_in"] == 15 * 60

    claims = jwt.decode(body["access_token"], TEST_JWT_SECRET, algorithms=["HS256"])
    assert (claims["sub"], claims["role"]) == (str(user.id), "dispatcher")
    assert claims["exp"] - claims["iat"] == ACCESS_TOKEN_TTL.total_seconds()

    stored = (await db_session.scalars(select(RefreshToken))).one()
    assert stored.user_id == user.id and stored.revoked_at is None
    assert stored.token_hash != refresh_cookie(response).encode()  # only the hash is kept


async def test_the_refresh_cookie_attributes(anon_client, db_session):
    await make_user(db_session)
    header = (await login(anon_client)).headers["set-cookie"]
    attributes = {part.strip().split("=")[0].lower() for part in header.split(";")}
    assert {"httponly", "secure", "samesite", "path", "max-age"} <= attributes
    assert "domain" not in attributes  # host-only: the API's own host
    assert "Path=/api/v1/auth" in header and "SameSite=lax" in header
    assert f"Max-Age={int(REFRESH_TOKEN_TTL.total_seconds())}" in header


async def test_login_ignores_the_case_of_the_email(anon_client, db_session):
    await make_user(db_session, email="Ana@Example.org")
    assert (await login(anon_client, email="  ana@EXAMPLE.org ")).status_code == 200


async def test_a_wrong_password_and_an_unknown_email_get_the_same_answer(
    anon_client, db_session, monkeypatch
):
    await make_user(db_session)
    verified: list[str | None] = []

    def spy(password_hash, password):
        verified.append(password_hash)
        return verify_password(password_hash, password)

    monkeypatch.setattr(auth_service, "verify_password", spy)
    wrong = await login(anon_client, password=WRONG)
    unknown = await login(anon_client, email="nobody@example.org")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Wrong email or password"}
    # The unknown email still ran one verify (against the dummy hash), so it takes as long.
    assert verified == [PASSWORD_HASH, None]
    assert "set-cookie" not in wrong.headers and "set-cookie" not in unknown.headers


async def test_a_disabled_user_cannot_sign_in(anon_client, db_session):
    await make_user(db_session, disabled_at=datetime.now(UTC))
    response = await login(anon_client)
    assert response.status_code == 403 and "disabled" in response.json()["detail"]
    # No hint about the account without the right password.
    assert (await login(anon_client, password=WRONG)).status_code == 401


@pytest.mark.parametrize("body", [{}, {"email": "a@b.c"}, {"email": "", "password": "x"}])
async def test_a_bad_login_body_is_422(anon_client, body):
    assert (await anon_client.post(f"{API}/auth/login", json=body)).status_code == 422


async def test_login_is_rate_limited_per_email(anon_client, db_session):
    await make_user(db_session)
    for _ in range(LOGIN_PER_EMAIL_PER_MINUTE):
        await login(anon_client, password=WRONG)
    assert (await login(anon_client)).status_code == 429


async def test_only_failed_logins_count_against_an_email(anon_client, db_session):
    await make_user(db_session)
    for _ in range(LOGIN_PER_EMAIL_PER_MINUTE):
        assert (await login(anon_client)).status_code == 200


def from_ip(ip: str) -> dict[str, str]:
    """Headers for a request through one trusted proxy from `ip` (see `client_ip`)."""
    return {"X-Forwarded-For": ip}


async def test_a_demo_account_is_not_locked_out_by_failed_logins(
    anon_client, db_session, monkeypatch
):
    """Its password is public, so there's nothing to guess: many failures from many addresses
    don't stop a visitor signing in."""
    monkeypatch.setattr(get_settings(), "TRUSTED_PROXY_HOPS", 1)
    email = "dispatcher@samarthansathi.demo"
    await make_user(db_session, email=email)
    for i in range(LOGIN_PER_EMAIL_PER_MINUTE * 3):
        body = {"email": email, "password": WRONG}
        response = await anon_client.post(
            f"{API}/auth/login", json=body, headers=from_ip(f"198.51.100.{i}")
        )
        assert response.status_code == 401
    response = await anon_client.post(
        f"{API}/auth/login",
        json={"email": email, "password": PASSWORD},
        headers=from_ip("203.0.113.9"),
    )
    assert response.status_code == 200


async def test_a_non_demo_email_is_still_limited_on_failures_from_many_ips(
    anon_client, db_session, monkeypatch
):
    monkeypatch.setattr(get_settings(), "TRUSTED_PROXY_HOPS", 1)
    await make_user(db_session)
    for i in range(LOGIN_PER_EMAIL_PER_MINUTE):
        body = {"email": "ana@example.org", "password": WRONG}
        await anon_client.post(f"{API}/auth/login", json=body, headers=from_ip(f"198.51.100.{i}"))
    response = await anon_client.post(
        f"{API}/auth/login",
        json={"email": "ana@example.org", "password": PASSWORD},
        headers=from_ip("203.0.113.9"),
    )
    assert response.status_code == 429


def test_the_exempt_emails_are_the_seeded_demo_accounts():
    assert DEMO_ACCOUNT_EMAILS == {a["email"] for a in DEMO_ACCOUNTS}


async def test_login_is_rate_limited_per_ip(anon_client):
    for i in range(LOGIN_PER_MINUTE):
        await login(anon_client, email=f"guess{i}@example.org")
    assert (await login(anon_client, email="another@example.org")).status_code == 429


# ----- access tokens -----


async def test_me_names_the_signed_in_user(anon_client, db_session):
    user = await make_user(db_session, role=Role.ADMIN)
    token = (await login(anon_client)).json()["access_token"]
    response = await anon_client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.json() == {"id": str(user.id), "email": user.email, "role": "admin"}


@pytest.mark.parametrize(
    "token",
    [
        "not-a-jwt",
        # Expired: issued 16 minutes ago.
        create_access_token(
            uuid.uuid4(), Role.ADMIN, TEST_JWT_SECRET, datetime.now(UTC) - timedelta(minutes=16)
        ),
        # Signed with another key.
        create_access_token(
            uuid.uuid4(), Role.ADMIN, "another-secret-padded-to-32-bytes!", datetime.now(UTC)
        ),
        # Unsigned ("alg": "none").
        jwt.encode(
            {"sub": str(uuid.uuid4()), "role": "admin", "iat": 0, "exp": 2**40}, None, "none"
        ),
        # No role claim.
        jwt.encode({"sub": str(uuid.uuid4()), "iat": 0, "exp": 2**40}, TEST_JWT_SECRET, "HS256"),
    ],
    ids=["garbage", "expired", "wrong-key", "alg-none", "no-role"],
)
async def test_a_bad_access_token_is_401(anon_client, token):
    response = await anon_client.get(f"{API}/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert set(response.json()) == {"detail"}  # the usual error shape (ADR 0014)


def test_an_access_token_expires_after_15_minutes():
    issued = datetime.now(UTC) - ACCESS_TOKEN_TTL + timedelta(seconds=5)
    token = create_access_token(uuid.uuid4(), Role.DISPATCHER, TEST_JWT_SECRET, issued)
    assert decode_access_token(token, TEST_JWT_SECRET).role is Role.DISPATCHER
    stale = create_access_token(
        uuid.uuid4(), Role.DISPATCHER, TEST_JWT_SECRET, issued - timedelta(seconds=10)
    )
    with pytest.raises(Exception, match="expired"):
        decode_access_token(stale, TEST_JWT_SECRET)


# ----- refresh -----


async def test_refresh_rotates_the_token(anon_client, db_session):
    user = await make_user(db_session)
    first = refresh_cookie(await login(anon_client))
    response = await refresh(anon_client, first)
    assert response.status_code == 200
    assert response.json()["user"]["id"] == str(user.id)
    second = refresh_cookie(response)
    assert second != first

    tokens = (await db_session.scalars(select(RefreshToken))).all()
    (old,) = [t for t in tokens if t.replaced_by is not None]
    (new,) = [t for t in tokens if t.id == old.replaced_by]
    assert old.revoked_at is not None and old.replaced_by == new.id
    assert new.family_id == old.family_id and new.revoked_at is None
    assert (await refresh(anon_client, second)).status_code == 200  # the new one works


async def end_reuse_grace(db_session) -> None:
    """Move every rotation back past REFRESH_REUSE_GRACE, as if the reuse came later."""
    await db_session.execute(
        update(RefreshToken)
        .where(RefreshToken.replaced_by.is_not(None))
        .values(revoked_at=RefreshToken.revoked_at - REFRESH_REUSE_GRACE - timedelta(seconds=1))
    )
    await db_session.commit()


async def test_reusing_a_rotated_token_revokes_the_whole_family(anon_client, db_session):
    await make_user(db_session)
    first = refresh_cookie(await login(anon_client))
    second = refresh_cookie(await refresh(anon_client, first))
    await end_reuse_grace(db_session)

    reused = await refresh(anon_client, first)  # someone replays the old cookie
    assert reused.status_code == 401 and "used twice" in reused.json()["detail"]
    assert 'refresh_token=""' in reused.headers["set-cookie"]  # cleared
    # The legitimate holder's newer token is dead too.
    assert (await refresh(anon_client, second)).status_code == 401
    tokens = (await db_session.scalars(select(RefreshToken))).all()
    assert all(t.revoked_at is not None for t in tokens)


async def test_a_rotated_token_within_the_grace_window_gets_a_pair_in_the_family(
    anon_client, db_session
):
    """Two tabs sent the same cookie: the second gets its own pair, and both tabs stay signed in."""
    await make_user(db_session)
    first = refresh_cookie(await login(anon_client))
    tab_a = refresh_cookie(await refresh(anon_client, first))
    again = await refresh(anon_client, first)
    assert again.status_code == 200
    tab_b = refresh_cookie(again)
    assert len({first, tab_a, tab_b}) == 3
    families = set((await db_session.scalars(select(RefreshToken.family_id))).all())
    assert len(families) == 1
    assert (await refresh(anon_client, tab_a)).status_code == 200
    assert (await refresh(anon_client, tab_b)).status_code == 200


async def test_the_grace_window_does_not_undo_a_logout(anon_client, db_session):
    await make_user(db_session)
    first = refresh_cookie(await login(anon_client))
    second = refresh_cookie(await refresh(anon_client, first))
    await anon_client.post(
        f"{API}/auth/logout",
        headers={**ORIGIN, "Cookie": f"{auth_routes.REFRESH_COOKIE}={second}"},
    )
    assert (await refresh(anon_client, first)).status_code == 401


async def test_another_login_is_another_family(anon_client, db_session):
    await make_user(db_session)
    laptop = refresh_cookie(await login(anon_client))
    phone = refresh_cookie(await login(anon_client))
    await refresh(anon_client, laptop)
    await end_reuse_grace(db_session)
    await refresh(anon_client, laptop)  # reuse: ends the laptop's family only
    assert (await refresh(anon_client, phone)).status_code == 200


async def test_refresh_without_a_cookie_is_204_with_no_body(anon_client):
    # Every page asks on load (it also wakes the server): no cookie is plain "not signed in", not
    # an error the browser logs. Nothing to clear either.
    response = await refresh(anon_client, None)
    assert response.status_code == 204
    assert response.content == b""
    assert "set-cookie" not in response.headers


async def test_refresh_with_an_unknown_token_is_401_and_clears_the_cookie(anon_client):
    response = await refresh(anon_client, "made-up-token")
    assert response.status_code == 401
    assert f'{auth_routes.REFRESH_COOKIE}=""' in response.headers["set-cookie"]


async def test_an_expired_refresh_token_is_401(anon_client, db_session):
    await make_user(db_session)
    token = refresh_cookie(await login(anon_client))
    stored = (await db_session.scalars(select(RefreshToken))).one()
    stored.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db_session.commit()
    assert (await refresh(anon_client, token)).status_code == 401


async def test_a_disabled_user_cannot_refresh(anon_client, db_session):
    user = await make_user(db_session)
    token = refresh_cookie(await login(anon_client))
    user.disabled_at = datetime.now(UTC)
    await db_session.commit()
    assert (await refresh(anon_client, token)).status_code == 401
    stored = (await db_session.scalars(select(RefreshToken))).one()
    assert stored.revoked_at is not None


async def test_a_role_change_takes_effect_at_the_next_refresh(anon_client, db_session):
    user = await make_user(db_session)
    token = refresh_cookie(await login(anon_client))
    user.role = Role.ADMIN
    await db_session.commit()
    assert (await refresh(anon_client, token)).json()["user"]["role"] == "admin"


@pytest.mark.parametrize(
    "origin",
    [{}, {"Origin": "https://evil.example"}, {"Origin": "null"}],
    ids=["none", "foreign", "null"],
)
async def test_refresh_and_logout_check_the_origin(anon_client, db_session, origin):
    await make_user(db_session)
    token = refresh_cookie(await login(anon_client))
    assert (await refresh(anon_client, token, origin=origin)).status_code == 403
    cookie = {"Cookie": f"{auth_routes.REFRESH_COOKIE}={token}"}
    logout = await anon_client.post(f"{API}/auth/logout", headers={**origin, **cookie})
    assert logout.status_code == 403
    assert (await refresh(anon_client, token)).status_code == 200  # still valid


@pytest.mark.parametrize(
    "origin", [{}, {"Origin": "https://evil.example"}], ids=["none", "foreign"]
)
async def test_refresh_without_a_cookie_still_checks_the_origin(anon_client, origin):
    assert (await refresh(anon_client, None, origin=origin)).status_code == 403


# ----- logout -----


async def test_logout_revokes_the_family_and_clears_the_cookie(anon_client, db_session):
    await make_user(db_session)
    first = refresh_cookie(await login(anon_client))
    second = refresh_cookie(await refresh(anon_client, first))
    cookie = {"Cookie": f"{auth_routes.REFRESH_COOKIE}={second}"}
    response = await anon_client.post(f"{API}/auth/logout", headers={**ORIGIN, **cookie})
    assert response.status_code == 204
    cleared = response.headers["set-cookie"]
    assert 'refresh_token=""' in cleared and "Max-Age=0" in cleared
    assert "Path=/api/v1/auth" in cleared
    assert (await refresh(anon_client, second)).status_code == 401
    tokens = (await db_session.scalars(select(RefreshToken))).all()
    assert all(t.revoked_at is not None for t in tokens)


async def test_logout_when_not_signed_in_is_still_204(anon_client):
    response = await anon_client.post(f"{API}/auth/logout", headers=ORIGIN)
    assert response.status_code == 204
