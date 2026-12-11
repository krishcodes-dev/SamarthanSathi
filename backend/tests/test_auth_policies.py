"""
Every route declares who may call it (gameplan 7.1, ADR 0027). The walk over app.routes fails on a
route with no policy, so a new route can't ship open by accident; the tables below are the contract
docs/api.md describes. Only FastAPI's own pages (/docs, /redoc, /openapi.json) are left out: they
are Starlette routes, public by design.
"""

import re
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.dependencies.models import Dependant
from fastapi.routing import APIRoute, RouteContext, iter_route_contexts

from app.api.policies import POLICIES, public, require_admin, require_dispatcher
from app.core.rate_limit import RateLimit
from app.main import app
from app.models.user import Role
from app.services.auth import ACCESS_TOKEN_TTL
from tests.conftest import auth_header
from tests.factories import create_request

API = "/api/v1"
# Each route as served: its full path, with the dependencies of the routers it sits in. (FastAPI
# keeps included routers nested, so app.routes alone lists only the top level.)
ROUTES = [r for r in iter_route_contexts(app.routes) if isinstance(r.original_route, APIRoute)]

PUBLIC = {
    "GET /",
    "GET /health",
    "GET /health/live",
    f"POST {API}/requests/preview",
    f"POST {API}/requests/submit",
    f"POST {API}/feedback/user",
    f"POST {API}/auth/login",
    f"POST {API}/auth/refresh",
    f"POST {API}/auth/logout",
    f"GET {API}/status/{{code}}",
    f"POST {API}/channels/telegram/webhook",  # Telegram only: the secret header (ADR 0033)
    f"GET {API}/channels/whatsapp/webhook",  # Meta only: the verify token (ADR 0034)
    f"POST {API}/channels/whatsapp/webhook",  # Meta only: the signature (ADR 0034)
}
ADMIN = {
    f"POST {API}/providers",
    f"PATCH {API}/providers/{{provider_id}}",
    f"POST {API}/resources",
    f"PATCH {API}/resources/{{resource_id}}",
    f"POST {API}/resources/{{resource_id}}/stock",
    f"POST {API}/resources/{{resource_id}}/archive",
    f"POST {API}/resources/{{resource_id}}/restore",
    f"GET {API}/audit",
}


def policies(dependant: Dependant) -> list:
    """Every policy anywhere in a route's dependency tree."""
    found = []
    for dependency in dependant.dependencies:
        if dependency.call in POLICIES:
            found.append(dependency.call)
        found += policies(dependency)
    return found


def name(route: RouteContext) -> str:
    (method,) = route.methods  # one method per route here
    return f"{method} {route.path}"


def by_policy(policy) -> set[str]:
    return {name(r) for r in ROUTES if policy in policies(r.dependant)}


def test_every_route_declares_exactly_one_policy():
    counts = {name(r): len(set(policies(r.dependant))) for r in ROUTES}
    assert {route: n for route, n in counts.items() if n != 1} == {}


def test_the_public_and_admin_routes_are_exactly_these():
    assert by_policy(public) == PUBLIC
    assert by_policy(require_admin) == ADMIN
    # Everything else is the dispatcher's: the queue, a request and its actions, the reads.
    assert by_policy(require_dispatcher) == {name(r) for r in ROUTES} - PUBLIC - ADMIN


def concrete(route: RouteContext) -> str:
    return re.sub(r"\{[^}]+\}", str(uuid.uuid4()), route.path)


SIGNED_IN = [r for r in ROUTES if name(r) not in PUBLIC]


@pytest.mark.parametrize("route", SIGNED_IN, ids=name)
async def test_no_token_is_401(anon_client, route):
    (method,) = route.methods
    response = await anon_client.request(method, concrete(route))
    assert response.status_code == 401, response.json()
    assert response.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("route", [r for r in ROUTES if name(r) in ADMIN], ids=name)
async def test_a_dispatcher_on_an_admin_route_is_403(anon_client, route):
    (method,) = route.methods
    response = await anon_client.request(
        method, concrete(route), headers=auth_header(Role.DISPATCHER)
    )
    assert response.status_code == 403
    assert response.json() == {"detail": "This needs the admin role"}


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("route", SIGNED_IN, ids=name)
async def test_every_role_with_the_policy_gets_past_it(anon_client, route, role, stream_clock):
    """The request reaches the route (and fails there on the made-up ids). /auth/me's own 401,
    for a user the database doesn't have, is the route's answer, not the policy's."""
    if name(route) in ADMIN and role is not Role.ADMIN:
        pytest.skip("covered by the 403 test")
    (method,) = route.methods
    headers = auth_header(role)
    if name(route) == f"GET {API}/stream":
        # The stream ends when its clock passes the token's expiry: put it there, so it returns
        # at once (the token itself has its whole life ahead).
        stream_clock[:] = [datetime.now(UTC) + ACCESS_TOKEN_TTL + timedelta(minutes=1)]
    response = await anon_client.request(method, concrete(route), headers=headers)
    if name(route) == f"GET {API}/auth/me":
        assert response.json() == {"detail": "This account no longer exists or is disabled"}
    else:
        assert response.status_code not in (401, 403)


# ----- allowed_actions depends on the caller -----


async def test_a_public_submit_offers_no_actions(anon_client, client):
    text = {"raw_text": "Medical emergency at Bandra Station, need ambulance immediately."}
    reporter = await anon_client.post(f"{API}/requests/submit", json=text)
    assert reporter.status_code == 201 and reporter.json()["allowed_actions"] == []
    # The same submit from a signed-in dispatcher (the dashboard's New report) lists theirs.
    dispatcher = await client.post(f"{API}/requests/submit", json=text)
    assert dispatcher.json()["allowed_actions"] == ["correct_quantity", "cancel", "duplicate"]


@pytest.mark.parametrize("role", list(Role))
async def test_both_roles_get_the_request_actions(anon_client, db_session, role):
    request_id = (await create_request(db_session)).id
    shown = await anon_client.get(f"{API}/requests/{request_id}", headers=auth_header(role))
    assert shown.json()["allowed_actions"] == ["correct_quantity", "cancel", "duplicate"]


async def test_a_bad_token_on_a_public_route_is_ignored(anon_client):
    text = {"raw_text": "Medical emergency at Bandra Station, need ambulance immediately."}
    response = await anon_client.post(
        f"{API}/requests/submit", json=text, headers={"Authorization": "Bearer expired-or-junk"}
    )
    assert response.status_code == 201 and response.json()["allowed_actions"] == []


# ----- every public route that does work is rate-limited (gameplan 7.4) -----

# No database and no CPU-heavy work: a limit would protect nothing. /health/live is Render's probe.
UNLIMITED_PUBLIC = {"GET /", "GET /health/live"}
# Limited per sender inside the route instead (ADRs 0033, 0034): every update comes from
# Telegram's or Meta's servers, so a per-IP limit would throttle every reporter together.
PER_SENDER_LIMIT = {
    f"POST {API}/channels/telegram/webhook",
    f"POST {API}/channels/whatsapp/webhook",
}


def limits(dependant: Dependant) -> list:
    """Every rate limit anywhere in a route's dependency tree (routers' included)."""
    found = []
    for dependency in dependant.dependencies:
        if isinstance(dependency.call, RateLimit):
            found.append(dependency.call)
        found += limits(dependency)
    return found


def test_every_public_route_has_a_rate_limit_except_the_static_ones():
    unlimited = {name(r) for r in ROUTES if not limits(r.dependant)} & PUBLIC
    assert unlimited == UNLIMITED_PUBLIC | PER_SENDER_LIMIT


def test_the_per_sender_routes_use_their_per_sender_limit():
    """Each webhook counts each sender with its own limit (tested in test_telegram.py and
    test_whatsapp.py); Meta's verification GET is limited per IP like any public route."""
    import inspect

    from app.core.rate_limit import whatsapp_verify_limit
    from app.services import telegram, whatsapp

    assert PER_SENDER_LIMIT <= PUBLIC
    assert "over_limit(db, telegram_chat_limit" in inspect.getsource(telegram.handle_update)
    assert "over_limit(db, whatsapp_sender_limit" in inspect.getsource(whatsapp.handle_message)
    (verify,) = [r for r in ROUTES if name(r) == f"GET {API}/channels/whatsapp/webhook"]
    assert limits(verify.dependant) == [whatsapp_verify_limit]
