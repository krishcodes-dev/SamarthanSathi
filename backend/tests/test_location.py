"""Landmark matching: exact names, whole-word noise removal, fuzzy matching on distinctive words."""

import pytest

from app.services.location import MUMBAI_LANDMARKS, normalize_location, resolve_location

# Above this the geocoder trusts the local match and skips Nominatim (geocoding.py).
LOCAL_FAST_PATH_CONFIDENCE = 0.85

# Real Mumbai stations that aren't in the gazetteer: each must go to Nominatim, not to a listed one.
UNLISTED_STATIONS = [
    "Govandi station",
    "Wadala station",
    "Chembur station",
    "Byculla station",
    "Mankhurd station",
    "Matunga station",
    "Mahim station",
    "Khar station",
    "Parel station",
    "Bhandup station",
    "Kandivali station",
    "Dahisar station",
    "Kanjurmarg station",
    "Vidyavihar station",
    "Sewri station",
    "Mumbra station",
    "Vasai station",
    "Virar station",
]


@pytest.mark.parametrize("name", list(MUMBAI_LANDMARKS))
def test_every_landmark_resolves_to_itself(name):
    match = resolve_location(name)
    assert match is not None
    assert match.value == name
    assert match.confidence > LOCAL_FAST_PATH_CONFIDENCE


@pytest.mark.parametrize("text", UNLISTED_STATIONS)
def test_unlisted_station_matches_nothing(text):
    assert resolve_location(text) is None


def test_typo_still_matches_its_station():
    match = resolve_location("ghatkoper station")
    assert match is not None
    assert match.value == "Ghatkopar Station"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("andheri station", "andheri station"),
        ("Gateway of India", "gateway of india"),
        ("near powai lake area", "powai lake"),
        ("juhu beach side", "juhu beach"),
        ("dadar station ke paas", "dadar station"),
    ],
)
def test_normalize_removes_whole_words_only(text, expected):
    assert normalize_location(text) == expected


def test_govandi_hospital_matches_nothing():
    # The gazetteer had a "Govindi Hospital" with Andheri Station's coordinates; no such hospital.
    assert resolve_location("Govandi hospital") is None


def test_cooper_hospital_is_in_vile_parle():
    # It was placed in Bandra, 5.7 km away; seed_resources.py has the right place.
    assert MUMBAI_LANDMARKS["Cooper Hospital"][:2] == (19.1078, 72.8362)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("andheri staion", "Andheri Station"),
        ("kurla staton", "Kurla Station"),
        ("KEM hosp", "KEM Hospital"),
        ("dadar stn", "Dadar Station"),
        ("sion hospitl", "Sion Hospital"),
    ],
)
def test_misspelt_generic_word_still_matches(text, expected):
    match = resolve_location(text)
    assert match is not None
    assert match.value == expected


@pytest.mark.parametrize("text", [s.replace("station", "stn") for s in UNLISTED_STATIONS])
def test_unlisted_station_abbreviated_matches_nothing(text):
    assert resolve_location(text) is None


@pytest.mark.parametrize(
    ("name", "point"),
    [
        # From the OpenStreetMap audit in PR #30: each was 1.0-2.0 km off.
        ("Nair Hospital", (18.9730, 72.8219)),
        ("Goregaon Station", (19.1650, 72.8511)),
        ("Rajawadi Hospital", (19.0788, 72.9014)),
        ("Sion Hospital", (19.0348, 72.8582)),
    ],
)
def test_audited_points(name, point):
    assert MUMBAI_LANDMARKS[name][:2] == point
