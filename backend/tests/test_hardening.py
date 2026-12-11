"""Hardening (gameplan 7.4): security headers on every response, and CORS for the dashboard's
origin only, with only the methods and headers it uses."""

from pathlib import Path

import pytest

from app.api.routes import preview
from app.core.config import get_settings
from app.core.security_headers import HSTS_MAX_AGE_SECONDS, SECURITY_HEADERS
from app.main import CORS_HEADERS, CORS_METHODS

API = "/api/v1"
RENDER_YAML = Path(__file__).resolve().parents[2] / "render.yaml"
DASHBOARD = "https://samarthansathi.krishcodes.dev"
ALLOWED = get_settings().CORS_ORIGINS[0]  # the tests run with the local dashboard's origins
OTHERS = [
    "https://evil.example",
    # A Vercel preview of this very dashboard: a different origin, so refused too.
    "https://samarthan-sathi-git-phase-7b-live-ethancodes-6969s-projects.vercel.app",
    "null",
]


def assert_security_headers(response) -> None:
    for name, value in SECURITY_HEADERS.items():
        assert response.headers.get(name) == value, name


def test_the_header_values():
    assert SECURITY_HEADERS == {
        "X-Content-Type-Options": "nosniff",
        "Referrer-Policy": "no-referrer",
        "Strict-Transport-Security": "max-age=31536000",
        "X-Frame-Options": "DENY",
        "Cross-Origin-Resource-Policy": "same-site",
    }
    assert HSTS_MAX_AGE_SECONDS == 365 * 24 * 3600


async def test_headers_on_successes_and_errors(client, anon_client):
    responses = [
        await anon_client.get("/health"),
        await anon_client.get("/health/live"),
        await anon_client.get(f"{API}/requests/queue"),  # 401
        await client.get(f"{API}/requests/00000000-0000-0000-0000-000000000000"),  # 404
        await client.post(f"{API}/requests/submit", json={}),  # 422
    ]
    assert [r.status_code for r in responses] == [200, 200, 401, 404, 422]
    for response in responses:
        assert_security_headers(response)


async def test_headers_on_an_unexpected_500(client, monkeypatch):
    def explode(text):
        raise RuntimeError("boom")

    monkeypatch.setattr(preview, "analyze_message", explode)
    response = await client.post(f"{API}/requests/preview", json={"raw_text": "Need water"})
    assert response.status_code == 500
    assert_security_headers(response)


async def test_headers_on_a_cors_preflight(anon_client):
    response = await anon_client.options(
        f"{API}/requests/queue",
        headers={"Origin": ALLOWED, "Access-Control-Request-Method": "GET"},
    )
    assert response.status_code == 200
    assert_security_headers(response)


# ----- CORS -----


async def test_the_dashboard_origin_gets_cors_with_credentials(anon_client):
    response = await anon_client.get("/health", headers={"Origin": ALLOWED})
    assert response.headers["access-control-allow-origin"] == ALLOWED
    assert response.headers["access-control-allow-credentials"] == "true"


@pytest.mark.parametrize("origin", OTHERS)
async def test_any_other_origin_is_not_allowed(anon_client, origin):
    # Browsers enforce Access-Control-Allow-Origin; the stock middleware sends it only to an
    # allowed origin (Access-Control-Allow-Credentials alone gives another page nothing).
    response = await anon_client.get("/health", headers={"Origin": origin})
    assert "access-control-allow-origin" not in response.headers
    preflight = await anon_client.options(
        f"{API}/auth/login",
        headers={"Origin": origin, "Access-Control-Request-Method": "POST"},
    )
    assert preflight.status_code == 400
    assert "access-control-allow-origin" not in preflight.headers


async def test_the_preflight_allows_only_the_methods_and_headers_the_dashboard_uses(anon_client):
    assert CORS_METHODS == ["GET", "POST", "PATCH"]
    assert CORS_HEADERS == ["Authorization", "Content-Type"]

    async def preflight(method: str, headers: str = "content-type"):
        return await anon_client.options(
            f"{API}/requests/queue",
            headers={
                "Origin": ALLOWED,
                "Access-Control-Request-Method": method,
                "Access-Control-Request-Headers": headers,
            },
        )

    assert (await preflight("PATCH", "authorization,content-type")).status_code == 200
    for method in ("DELETE", "PUT"):
        assert (await preflight(method)).status_code == 400
    assert (await preflight("GET", "x-custom")).status_code == 400


def test_production_allows_only_the_deployed_dashboard():
    # render.yaml's CORS_ORIGINS entry: the key, then its value on the next line.
    lines = [line.strip() for line in RENDER_YAML.read_text().splitlines()]
    value = lines[lines.index("- key: CORS_ORIGINS") + 1]
    assert value == f"value: '[\"{DASHBOARD}\"]'"
