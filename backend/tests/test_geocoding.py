"""Nominatim client: the on/off setting, the bounded cache, error handling and the rate limit.
Nominatim itself is replaced by a fake; the network blocker would stop the real one."""

from collections.abc import Iterator
from types import SimpleNamespace

import pytest
from geopy.exc import GeocoderTimedOut
from geopy.geocoders import Nominatim

from app.core.config import get_settings
from app.services import geocoding
from app.services.geocoding import (
    ANYWHERE_MATCH_CONFIDENCE,
    GEOCODE_CACHE_SIZE,
    NOMINATIM_MIN_INTERVAL_S,
    REGION_MATCH_CONFIDENCE,
    resolve_location_smart,
)

PLACE = SimpleNamespace(
    address="R City Mall, Ghatkopar, Mumbai", latitude=19.0997, longitude=72.9164
)
# The real cached functions, so the fixture can clear them even while a test has replaced one.
CACHED = (geocoding._geocode, geocoding._rate_limited_geocode)


class FakeNominatim:
    """Answers from a dict of query -> place (or an exception to raise); counts calls."""

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.calls: list[str] = []

    def __call__(self, query: str):
        self.calls.append(query)
        answer = self.answers.get(query)
        if isinstance(answer, Exception):
            raise answer
        return answer


@pytest.fixture(autouse=True)
def fresh_caches() -> Iterator[None]:
    for cached in CACHED:
        cached.cache_clear()
    yield
    for cached in CACHED:
        cached.cache_clear()


@pytest.fixture
def enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "GEOCODING_EXTERNAL_ENABLED", True)


def use_fake(monkeypatch: pytest.MonkeyPatch, answers: dict) -> FakeNominatim:
    fake = FakeNominatim(answers)
    monkeypatch.setattr(geocoding, "_rate_limited_geocode", lambda: fake)
    return fake


def test_disabled_geocoder_makes_no_call(monkeypatch):
    fake = use_fake(monkeypatch, {})
    assert get_settings().GEOCODING_EXTERNAL_ENABLED is False  # the test default
    assert resolve_location_smart("R City Mall") is None
    assert fake.calls == []


@pytest.mark.usefixtures("enabled")
def test_region_match_comes_first(monkeypatch):
    use_fake(monkeypatch, {"r city mall, mumbai, india": PLACE})
    result = resolve_location_smart("R City Mall")
    assert result["confidence"] == REGION_MATCH_CONFIDENCE
    assert (result["lat"], result["lng"]) == (PLACE.latitude, PLACE.longitude)


@pytest.mark.usefixtures("enabled")
def test_match_outside_the_region_is_flagged(monkeypatch):
    use_fake(monkeypatch, {"r city mall": PLACE})
    result = resolve_location_smart("R City Mall")
    assert result["confidence"] == ANYWHERE_MATCH_CONFIDENCE
    assert result["flags"] == ["verify_city"]


@pytest.mark.usefixtures("enabled")
def test_repeated_place_is_served_from_the_cache(monkeypatch):
    fake = use_fake(monkeypatch, {"r city mall, mumbai, india": PLACE})
    resolve_location_smart("R City Mall")
    resolve_location_smart("  r city   MALL ")  # same place after normalising
    assert fake.calls == ["r city mall, mumbai, india"]


def test_cache_is_bounded():
    assert geocoding._geocode.cache_info().maxsize == GEOCODE_CACHE_SIZE


@pytest.mark.usefixtures("enabled")
def test_failure_returns_none_and_is_not_cached(monkeypatch):
    fake = use_fake(monkeypatch, {"r city mall, mumbai, india": GeocoderTimedOut("slow")})
    assert resolve_location_smart("R City Mall") is None
    fake.answers["r city mall, mumbai, india"] = PLACE
    assert resolve_location_smart("R City Mall")["lat"] == PLACE.latitude
    assert len(fake.calls) == 2  # the timeout wasn't remembered as "not found"


def test_requests_are_spaced_at_least_one_second_apart(monkeypatch):
    # The real limiter around a fake Nominatim.geocode, on a fake clock: sleeping advances it.
    monkeypatch.setattr(Nominatim, "geocode", lambda self, query: None)
    limiter = geocoding._rate_limited_geocode()
    now = [1000.0]
    waits: list[float] = []

    def fake_sleep(seconds: float) -> None:
        waits.append(seconds)
        now[0] += seconds

    monkeypatch.setattr(limiter, "_clock", lambda: now[0])
    monkeypatch.setattr(limiter, "_sleep", fake_sleep)
    limiter("first")
    now[0] += 0.25  # the second request comes a quarter of a second later
    limiter("second")
    assert limiter.min_delay_seconds == NOMINATIM_MIN_INTERVAL_S == 1.0
    assert waits == [pytest.approx(0.75)]
