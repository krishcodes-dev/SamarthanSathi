"""Deployment (Phase 5A): hosted database URLs, rate limits on writes, the nightly demo reset, and
the production auth settings and demo accounts (Phase 7A).

Every URL here is made up: no real host, user or password.
"""

import logging
import ssl
import uuid
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import delete, func, select, text, update
from sqlalchemy.engine import make_url
from starlette.requests import Request

import reset_demo
from app.core import config, rate_limit
from app.core.config import (
    DEV_JWT_SECRET,
    MIN_JWT_SECRET_BYTES,
    Settings,
    asyncpg_engine_args,
    check_production_auth,
    get_settings,
    to_asyncpg_url,
    to_psycopg2_url,
)
from app.core.database import Base
from app.core.rate_limit import RateLimit, client_ip
from app.models.audit import AuditEvent
from app.models.crisis import (
    Channel,
    CrisisRequest,
    DispatchLog,
    InboundMessage,
    MessageKind,
    OutboundMessage,
    Provider,
    RequestStatus,
    Resource,
)
from app.models.feedback import DispatcherFeedback, ReporterCorrection, UserFeedback
from app.models.user import RefreshToken, Role, User
from app.services import geocoding
from app.services.pipeline import InvalidMessage
from reset_demo import (
    SAMPLE_REPORTS,
    TABLES,
    confirmed,
    describe_target,
    reset,
    seed_sample_reports,
)
from seed_resources import (
    DEMO_ACCOUNTS,
    RESOURCES,
    provider_seed_id,
    seed_id,
    seed_statements,
    user_seed_id,
)
from tests.factories import create_request, create_resource

API = "/api/v1"
HOST = "ep-made-up-123.ap-southeast-1.aws.example.tech"
CREDENTIALS = "demo_owner:s3cr%40t"  # made up  # pragma: allowlist secret
NEON_STYLE = f"postgresql://{CREDENTIALS}@{HOST}/demo?sslmode=require&channel_binding=require"

# ----- database URLs -----


def test_a_neon_style_url_becomes_an_asyncpg_url_with_ssl():
    assert (
        to_asyncpg_url(NEON_STYLE) == f"postgresql+asyncpg://{CREDENTIALS}@{HOST}/demo?ssl=require"
    )


def test_the_alembic_url_verifies_tls_in_full(monkeypatch):
    monkeypatch.setattr(config, "ca_bundle", lambda: "/certs/ca.crt")
    url = make_url(to_psycopg2_url(to_asyncpg_url(NEON_STYLE)))
    assert url.drivername == "postgresql+psycopg2"
    assert dict(url.query) == {
        "sslmode": "verify-full",  # Neon's URL said require, which checks nothing
        "sslrootcert": "/certs/ca.crt",
        "channel_binding": "require",
    }


def test_channel_binding_only_where_libpq_has_it(monkeypatch):
    monkeypatch.setattr(config, "ca_bundle", lambda: "/certs/ca.crt")
    monkeypatch.setattr(config, "_libpq_version", lambda: 100000)  # libpq 10
    url = make_url(to_psycopg2_url(to_asyncpg_url(NEON_STYLE)))
    assert "channel_binding" not in url.query and url.query["sslmode"] == "verify-full"


@pytest.mark.parametrize("mode", ["disable", "allow", "prefer"])
def test_urls_that_dont_ask_for_tls_are_left_alone(mode):
    """The local and CI databases have no TLS: verification applies only when the URL asks."""
    url = f"postgresql+asyncpg://u@localhost/x?ssl={mode}"
    assert asyncpg_engine_args(url) == (url, {})
    assert make_url(to_psycopg2_url(url)).query == {"sslmode": mode}


def test_a_local_url_without_ssl_gets_no_tls():
    url = "postgresql+asyncpg://u@localhost/x"
    assert asyncpg_engine_args(url) == (url, {})
    assert to_psycopg2_url(url) == "postgresql+psycopg2://u@localhost/x"


@pytest.mark.parametrize("mode", ["require", "verify-ca", "verify-full"])
def test_the_app_engine_verifies_tls_in_full(mode):
    url, connect_args = asyncpg_engine_args(f"postgresql+asyncpg://u@{HOST}/demo?ssl={mode}")
    assert url == f"postgresql+asyncpg://u@{HOST}/demo"  # the context replaces the parameter
    context = connect_args["ssl"]
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
    assert context.cert_store_stats()["x509_ca"] > 0  # the CA bundle is loaded


def test_the_ca_bundle_prefers_ssl_cert_file(tmp_path, monkeypatch):
    bundle = tmp_path / "ca.pem"
    bundle.write_text("certs")
    monkeypatch.setenv("SSL_CERT_FILE", str(bundle))
    assert config.ca_bundle() == str(bundle)


def test_no_ca_bundle_at_all_stops_the_start(tmp_path, monkeypatch):
    """Better no database than an unverified one: the migration fails, the old version serves."""
    missing = str(tmp_path / "none.pem")
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.setattr(config, "SYSTEM_CA_BUNDLE", missing)
    paths = ssl.get_default_verify_paths()._replace(cafile=missing)
    monkeypatch.setattr(config.ssl, "get_default_verify_paths", lambda: paths)
    with pytest.raises(RuntimeError, match="ca-certificates"):
        config.ca_bundle()


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://someone@localhost:5432/samarthansathi_dev",
        "postgresql+asyncpg://someone@localhost/samarthansathi_dev",
    ],
)
def test_a_local_asyncpg_url_is_unchanged(url):
    assert to_asyncpg_url(url) == url


def test_postgres_scheme_is_accepted():
    assert to_asyncpg_url("postgres://u@db.example.test/x") == (
        "postgresql+asyncpg://u@db.example.test/x"
    )


def test_a_non_postgres_url_is_refused():
    with pytest.raises(ValueError, match="PostgreSQL"):
        Settings(DATABASE_URL="mysql://u@db.example.test/x")


def test_settings_store_the_asyncpg_form():
    assert Settings(DATABASE_URL=NEON_STYLE).DATABASE_URL == to_asyncpg_url(NEON_STYLE)


# ----- client address -----


def make_request(peer: str, forwarded: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "headers": headers, "client": (peer, 1234)})


def test_without_a_trusted_proxy_the_socket_peer_counts():
    assert client_ip(make_request("10.0.0.1", "1.2.3.4"), trusted_proxy_hops=0) == "10.0.0.1"


def test_behind_one_proxy_the_rightmost_forwarded_address_counts():
    # The client sent "6.6.6.6" itself; the proxy appended the address it really saw.
    request = make_request("10.0.0.1", "6.6.6.6, 203.0.113.7")
    assert client_ip(request, trusted_proxy_hops=1) == "203.0.113.7"


def test_on_render_the_third_entry_from_the_right_counts():
    # The chain measured on Render (ADR 0023): forged entries, the client, Cloudflare, the LB.
    request = make_request("10.30.28.137", "6.6.6.6, 203.0.113.7, 172.71.124.146, 10.30.28.137")
    assert client_ip(request, trusted_proxy_hops=3) == "203.0.113.7"


def test_a_missing_forwarded_header_falls_back_to_the_peer():
    assert client_ip(make_request("10.0.0.1"), trusted_proxy_hops=1) == "10.0.0.1"


# ----- the limiter -----


async def test_the_limit_allows_exactly_n_calls_per_window():
    limit = RateLimit(limit=2)
    request = make_request("10.0.0.1")
    await limit(request)
    await limit(request)
    with pytest.raises(Exception) as excinfo:
        await limit(request)
    assert excinfo.value.status_code == 429
    assert 1 <= int(excinfo.value.headers["Retry-After"]) <= rate_limit.WINDOW_SECONDS


async def test_each_address_has_its_own_count():
    limit = RateLimit(limit=1)
    await limit(make_request("10.0.0.1"))
    await limit(make_request("10.0.0.2"))  # a different client is not blocked


async def test_a_new_window_starts_the_count_again(fresh_rate_limits):
    limit = RateLimit(limit=1)
    await limit(make_request("10.0.0.1"))
    fresh_rate_limits[0] += rate_limit.WINDOW_SECONDS
    await limit(make_request("10.0.0.1"))


async def test_a_burst_across_a_windows_edge_starts_a_fresh_count(fresh_rate_limits):
    """The documented fixed-window behaviour: up to 2 × limit calls fit across an edge."""
    limit = RateLimit(limit=3)
    window_end = (fresh_rate_limits[0] // rate_limit.WINDOW_SECONDS + 1) * rate_limit.WINDOW_SECONDS
    fresh_rate_limits[0] = window_end - 0.001
    for _ in range(3):
        await limit(make_request("10.0.0.1"))
    fresh_rate_limits[0] = window_end
    for _ in range(3):
        await limit(make_request("10.0.0.1"))  # a fresh count: none of these is refused
    with pytest.raises(HTTPException) as excinfo:
        await limit(make_request("10.0.0.1"))
    assert excinfo.value.status_code == 429


@pytest.mark.parametrize(
    ("limit", "path", "body"),
    [
        (rate_limit.preview_limit, "/requests/preview", {"raw_text": "Need water at Bandra"}),
        (rate_limit.submit_limit, "/requests/submit", {"raw_text": "Need water at Bandra"}),
        (rate_limit.feedback_limit, "/feedback/user", {"is_correct": True}),
        (rate_limit.feedback_limit, "/feedback/dispatcher", {}),
    ],
)
async def test_write_routes_answer_429_with_the_error_contract(client, limit, path, body):
    # Over the limit, the limiter answers before the body is even used.
    for _ in range(limit.limit):
        await limit(make_request("127.0.0.1"))
    response = await client.post(f"{API}{path}", json=body)
    assert response.status_code == 429
    assert set(response.json()) == {"detail"} and "Too many requests" in response.json()["detail"]
    assert "retry-after" in response.headers


async def test_dispatch_is_rate_limited(client):
    for _ in range(rate_limit.dispatch_limit.limit):
        await rate_limit.dispatch_limit(make_request("127.0.0.1"))
    url = f"{API}/requests/00000000-0000-0000-0000-000000000001/dispatch/"
    response = await client.post(url + "00000000-0000-0000-0000-000000000002")
    assert response.status_code == 429


async def test_health_is_rate_limited_and_the_liveness_probe_is_not(anon_client):
    for _ in range(rate_limit.health_limit.limit):
        await rate_limit.health_limit(make_request("127.0.0.1"))
    assert (await anon_client.get("/health")).status_code == 429
    for _ in range(rate_limit.HEALTH_PER_MINUTE * 2):
        assert (await anon_client.get("/health/live")).status_code == 200


async def test_logout_is_rate_limited(anon_client):
    for _ in range(rate_limit.logout_limit.limit):
        await rate_limit.logout_limit(make_request("127.0.0.1"))
    response = await anon_client.post(
        f"{API}/auth/logout", headers={"Origin": "http://localhost:5173"}
    )
    assert response.status_code == 429


async def test_reads_are_not_rate_limited(client):
    for limit in rate_limit.ALL_LIMITS:
        for _ in range(limit.limit):
            await limit(make_request("127.0.0.1"))
    assert (await client.get(f"{API}/requests/queue")).status_code == 200


def test_every_limit_is_listed_for_the_test_reset():
    named = {v for v in vars(rate_limit).values() if isinstance(v, RateLimit)}
    assert named == set(rate_limit.ALL_LIMITS)


# ----- the demo reset -----


@pytest.mark.parametrize(
    ("environ", "allowed"),
    [({}, False), ({"DEMO_RESET_CONFIRM": "no"}, False), ({"DEMO_RESET_CONFIRM": "yes"}, True)],
)
def test_the_reset_needs_explicit_confirmation(environ, allowed):
    assert confirmed(environ) is allowed


def test_the_reset_target_is_described_without_credentials():
    described = describe_target(NEON_STYLE)
    assert described == f"host={HOST} port=5432 database=demo"
    assert "s3cr" not in described and "demo_owner" not in described


def test_the_reset_workflow_reads_its_secret_from_the_demo_environment():
    workflow = (config.ENV_FILE.parents[1] / ".github/workflows/demo-reset.yml").read_text()
    assert "    environment:\n      name: demo\n      deployment: false\n" in workflow
    assert "zizmor: ignore" not in workflow
    # In this repository an empty secret fails the run; a fork only gets a notice.
    here = "github.repository == 'krishcodes-dev/SamarthanSathi'"
    fail = workflow.index(f"if: env.DATABASE_URL == '' && {here}")
    assert "exit 1" in workflow[fail : workflow.index("- name:", fail)]
    assert "if: env.DATABASE_URL == '' && github.repository != 'krishcodes-dev/SamarthanSathi'" in (
        workflow
    )


def test_the_reset_empties_every_table_the_app_has():
    # A new table must be added to TABLES (or deliberately left out here).
    assert set(TABLES) == set(Base.metadata.tables)


async def test_the_reset_leaves_only_the_seeded_resources(db_session):
    extra = await create_resource(db_session, provider_name="made up shelter")
    request = await create_request(db_session)
    db_session.add(UserFeedback(request_id=request.id, is_correct=True))
    db_session.add(DispatchLog(request_id=request.id, resource_id=extra.id, dispatched_quantity=1))
    await db_session.flush()

    await reset(db_session)  # inside the test's transaction, rolled back afterwards

    async def total(model) -> int:
        return await db_session.scalar(select(func.count()).select_from(model))

    assert await total(Resource) == len(RESOURCES) == 33
    assert [await total(m) for m in (CrisisRequest, DispatchLog, UserFeedback)] == [0, 0, 0]


# What the rules make of each sample report: urgency, need and place (ADR 0039).
SAMPLES_SCORED = [
    ("U1", "medical", "Dadar Station"),
    ("U1", "rescue", "Kurla West"),
    ("U2", "medical", "Malad West"),
    ("U3", "water", "Dharavi"),
    ("U3", "food", "Ghatkopar East"),
    ("U4", "shelter", "Powai"),
]


async def test_the_reset_leaves_the_six_sample_reports_scored_by_the_rules_twice_over(
    db_session, monkeypatch
):
    # With the geocoder on, a place outside the gazetteer would reach it: fail the test if any does
    # (pytest.fail raises a BaseException, so the geocoder's own `except` can't hide it).
    monkeypatch.setattr(get_settings(), "GEOCODING_EXTERNAL_ENABLED", True)
    monkeypatch.setattr(
        geocoding, "_geocode", lambda query: pytest.fail(f"geocoder called for {query!r}")
    )
    await create_request(db_session)  # last night's, gone after the reset

    for _ in range(2):  # a second run leaves the same six, not twelve
        await reset(db_session)
        codes = await seed_sample_reports(db_session)

    # One transaction here, so created_at can't order them: put them in the samples' order.
    found = {r.raw_text: r for r in (await db_session.scalars(select(CrisisRequest))).all()}
    assert sorted(found) == sorted(SAMPLE_REPORTS)
    requests = [found[text] for text in SAMPLE_REPORTS]
    assert [
        (r.urgency_level[:2], r.need_type, r.extraction["location"]) for r in requests
    ] == SAMPLES_SCORED
    assert {r.channel for r in requests} == {Channel.WEB}
    assert {r.status for r in requests} == {RequestStatus.NEW}  # never dispatched
    assert all(r.latitude is not None for r in requests)  # each one on the map
    assert await db_session.scalar(select(func.count()).select_from(DispatchLog)) == 0
    # What it reports is what intake made: the codes of the six open requests
    assert sorted(codes) == sorted(r.reference_code for r in requests)


async def test_a_refused_sample_is_left_out_of_the_count(db_session, monkeypatch):
    real = reset_demo.intake

    async def refuse_the_third(session, message):
        if message.external_id.endswith("-3"):
            raise InvalidMessage(["not a crisis message"])
        return await real(session, message)

    monkeypatch.setattr(reset_demo, "intake", refuse_the_third)
    await reset(db_session)
    codes = await seed_sample_reports(db_session)
    assert len(codes) == len(SAMPLE_REPORTS) - 1


@pytest.mark.parametrize(("opened", "exit_code"), [(6, 0), (5, 1)])
def test_the_reset_exits_non_zero_unless_six_samples_opened_and_logs_their_codes(
    monkeypatch, caplog, opened, exit_code
):
    codes = [f"AAAA-{n:04d}" for n in range(opened)]

    async def fake_reset(skip_within=None) -> list[str]:
        return codes

    monkeypatch.setenv("DEMO_RESET_CONFIRM", "yes")
    monkeypatch.setattr(reset_demo.command, "upgrade", lambda *args: None)
    monkeypatch.setattr(reset_demo, "reset_database", fake_reset)
    caplog.set_level(logging.INFO, logger="reset_demo")
    assert reset_demo.main() == exit_code
    assert ", ".join(codes) in caplog.text  # sample data: safe to print


# ----- a scheduled run skips when a complete reset is recent -----

SCHEDULED_WINDOW = timedelta(hours=12)


def reset_in_this_session(monkeypatch, db_session) -> None:
    """reset_database works in the test's own session (rolled back afterwards), not a new one."""

    @asynccontextmanager
    async def same_session():
        yield db_session

    async def no_dispose() -> None:
        pass

    monkeypatch.setattr(reset_demo, "get_sessionmaker", lambda: same_session)
    monkeypatch.setattr(reset_demo, "get_engine", lambda: SimpleNamespace(dispose=no_dispose))


async def samples_received(db_session, ago: timedelta) -> None:
    await db_session.execute(
        update(InboundMessage)
        .where(InboundMessage.external_id.like(f"{reset_demo.SAMPLE_ID_PREFIX}%"))
        .values(received_at=func.now() - ago)
    )


async def test_a_scheduled_run_inside_the_window_skips_and_changes_nothing(
    db_session, monkeypatch, caplog
):
    reset_in_this_session(monkeypatch, db_session)
    await reset_demo.reset_database()  # the manual run at 14:23
    await samples_received(db_session, timedelta(hours=1))
    since = await create_request(db_session)  # a report after it, which a reset would delete
    caplog.set_level(logging.INFO, logger="reset_demo")

    assert await reset_demo.reset_database(skip_within=SCHEDULED_WINDOW) is None
    assert (
        await db_session.scalar(select(CrisisRequest.id).where(CrisisRequest.id == since.id))
        is not None
    )
    assert "Skipped" in caplog.text and "last complete reset finished at" in caplog.text


@pytest.mark.parametrize(
    "case",
    ["outside the window", "a sample short", "a manual run"],
)
async def test_the_reset_runs_outside_the_window_when_short_or_by_hand(
    db_session, monkeypatch, case
):
    reset_in_this_session(monkeypatch, db_session)
    await reset_demo.reset_database()
    await samples_received(db_session, timedelta(hours=13 if case == "outside the window" else 1))
    if case == "a sample short":
        await db_session.execute(
            delete(InboundMessage).where(
                InboundMessage.external_id == f"{reset_demo.SAMPLE_ID_PREFIX}3"
            )
        )
    since = await create_request(db_session)
    window = None if case == "a manual run" else SCHEDULED_WINDOW

    codes = await reset_demo.reset_database(skip_within=window)
    assert codes is not None and len(codes) == len(SAMPLE_REPORTS)
    assert (
        await db_session.scalar(select(CrisisRequest.id).where(CrisisRequest.id == since.id))
        is None
    )  # reset


@pytest.mark.parametrize(
    ("environ", "window"),
    [
        ({}, None),
        ({"DEMO_RESET_SKIP_WITHIN_HOURS": ""}, None),
        ({"DEMO_RESET_SKIP_WITHIN_HOURS": "12"}, SCHEDULED_WINDOW),
    ],
    ids=["unset", "empty (a manual run)", "schedule"],
)
def test_main_passes_the_window_only_when_the_workflow_sets_it(monkeypatch, environ, window):
    seen = []

    async def fake_reset(skip_within=None):
        seen.append(skip_within)
        return None  # skipped: exits 0

    monkeypatch.delenv("DEMO_RESET_SKIP_WITHIN_HOURS", raising=False)
    for key, value in {"DEMO_RESET_CONFIRM": "yes", **environ}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(reset_demo.command, "upgrade", lambda *args: None)
    monkeypatch.setattr(reset_demo, "reset_database", fake_reset)
    assert reset_demo.main() == 0
    assert seen == [window]


def test_the_workflow_sets_the_window_for_schedule_events_only():
    workflow = (config.ENV_FILE.parents[1] / ".github/workflows/demo-reset.yml").read_text()
    assert (
        "DEMO_RESET_SKIP_WITHIN_HOURS: ${{ github.event_name == 'schedule' && '12' || '' }}"
        in workflow
    )


async def test_the_reset_empties_a_row_in_every_table(db_session):
    """A live night's worth of rows, one in every table, including the ones a foreign key protects
    (ON DELETE RESTRICT from dispatch_logs to resources, Phase 6B): one TRUNCATE takes them all."""
    extra = await create_resource(db_session, provider_name="made up shelter")
    request = await create_request(db_session)
    user = User(id=uuid.uuid4(), email="night@example.org", password_hash="x", role=Role.ADMIN)
    db_session.add(user)
    await db_session.flush()
    token = RefreshToken(
        id=uuid.uuid4(),
        user_id=user.id,
        family_id=uuid.uuid4(),
        token_hash=b"0" * 32,
        expires_at=datetime.now(UTC) + timedelta(days=1),
    )
    db_session.add_all(
        [
            token,
            DispatchLog(request_id=request.id, resource_id=extra.id, dispatched_quantity=1),
            AuditEvent(
                actor=str(user.id),
                action="dispatched",
                entity_type="request",
                entity_id=request.id,
                changes={},
            ),
            UserFeedback(request_id=request.id, is_correct=True),
            DispatcherFeedback(request_id=request.id, extraction_rating=4),
            InboundMessage(channel=Channel.WEB, external_id="night-1", request_id=request.id),
            OutboundMessage(
                key="night-1",
                channel=Channel.TELEGRAM,
                recipient="1",
                kind=MessageKind.REPLY,
                text="night",
            ),
            ReporterCorrection(
                request_id=request.id,
                corrected={},
                original_extraction={},
                original_urgency={},
            ),
        ]
    )
    await db_session.flush()

    async def counts() -> dict[str, int]:
        rows = {}
        for table in TABLES:
            rows[table] = await db_session.scalar(text(f"SELECT count(*) FROM {table}"))
        return rows

    assert all(n > 0 for n in (await counts()).values()), await counts()

    await reset(db_session)  # inside the test's transaction, rolled back afterwards

    seeded = {"resources": 33, "providers": 33, "users": len(DEMO_ACCOUNTS)}
    assert await counts() == {table: seeded.get(table, 0) for table in TABLES}


async def test_the_seed_is_idempotent_with_deterministic_ids(db_session):
    async def seed() -> None:
        for statement in seed_statements():
            await db_session.execute(statement)

    await seed()
    lilavati = await db_session.get(Resource, seed_id("Lilavati Hospital Ambulance Service"))
    assert lilavati.provider_id == provider_seed_id("Lilavati Hospital Ambulance Service")

    # Change the demo rows the way the admin routes can, then seed again: back to the seed.
    await db_session.execute(update(Resource).values(quantity_available=0, archived_at=func.now()))
    await db_session.execute(update(Provider).values(name=Provider.name + " (renamed)"))
    await seed()
    await seed()
    db_session.expire_all()
    seeded = {seed_id(r["provider_name"]): r for r in RESOURCES}
    rows = (await db_session.scalars(select(Resource).where(Resource.id.in_(seeded)))).all()
    assert len(rows) == 33
    for row in rows:
        expected = seeded[row.id]
        assert (row.quantity_available, row.archived_at) == (expected["quantity_available"], None)
        assert row.provider.name == expected["provider_name"]
    total = await db_session.scalar(
        select(func.count())
        .select_from(Provider)
        .where(Provider.id.in_([r.provider_id for r in rows]))
    )
    assert total == 33


# ----- auth in production (ADR 0027) -----

GOOD_SECRET = "a" * MIN_JWT_SECRET_BYTES  # pragma: allowlist secret


@pytest.mark.parametrize(
    "overrides",
    [
        {},
        {"JWT_SECRET": "too-short"},  # pragma: allowlist secret (made up)
        {"JWT_SECRET": DEV_JWT_SECRET},
        {"JWT_SECRET": GOOD_SECRET, "REFRESH_COOKIE_SECURE": False},
    ],
    ids=["missing", "short", "the-published-dev-secret", "insecure-cookie"],
)
def test_production_refuses_to_start_without_a_real_jwt_secret(overrides):
    settings = Settings(
        DATABASE_URL=NEON_STYLE, ENV="production", **{"JWT_SECRET": None, **overrides}
    )
    with pytest.raises(RuntimeError, match="JWT_SECRET|Secure") as refused:
        check_production_auth(settings)
    # The message names the setting, never a value: no URL, no secret in the log.
    assert "s3cr" not in str(refused.value) and "too-short" not in str(refused.value)


def test_production_starts_with_a_jwt_secret():
    settings = Settings(DATABASE_URL=NEON_STYLE, ENV="production", JWT_SECRET=GOOD_SECRET)
    check_production_auth(settings)
    assert settings.jwt_secret == GOOD_SECRET


def test_get_settings_runs_the_production_check(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.delenv("JWT_SECRET")
    get_settings.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="JWT_SECRET must be set"):
            get_settings()
    finally:
        monkeypatch.undo()
        get_settings.cache_clear()
    assert get_settings().ENV == "development"


def test_outside_production_the_dev_secret_stands_in():
    assert Settings(DATABASE_URL=NEON_STYLE, JWT_SECRET=None).jwt_secret == DEV_JWT_SECRET


# ----- demo accounts (gameplan 7.2) -----


async def test_the_reset_keeps_the_demo_accounts_and_ends_every_session(db_session, anon_client):
    await reset(db_session)
    # Sign in as each demo account, as the landing page offers.
    for account in DEMO_ACCOUNTS:
        response = await anon_client.post(
            f"{API}/auth/login",
            json={"email": account["email"], "password": account["password"]},
        )
        assert response.json()["user"] == {
            "id": str(user_seed_id(account["email"])),
            "email": account["email"],
            "role": account["role"].value,
        }
    db_session.add(User(email="someone@example.org", password_hash="x", role=Role.ADMIN))
    await db_session.flush()
    assert await db_session.scalar(select(func.count()).select_from(RefreshToken)) == 2

    await reset(db_session)

    users = (await db_session.scalars(select(User).order_by(User.email))).all()
    assert [(u.id, u.role) for u in users] == [
        (user_seed_id(a["email"]), a["role"]) for a in DEMO_ACCOUNTS
    ]
    assert await db_session.scalar(select(func.count()).select_from(RefreshToken)) == 0


def test_the_demo_accounts_are_one_admin_and_one_dispatcher():
    assert sorted(a["role"] for a in DEMO_ACCOUNTS) == [Role.ADMIN, Role.DISPATCHER]
