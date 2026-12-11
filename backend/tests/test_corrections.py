"""Corrections sent with submit (Phase 3.7f, ADR 0017): applied, stored, and used by matching."""

import pytest
from sqlalchemy import select

from app.models.crisis import CrisisRequest, ResourceType
from app.models.feedback import ReporterCorrection
from app.services.pipeline import (
    CORRECTED_FLAG,
    CORRECTED_NEED_TYPE_CONFIDENCE,
    UNRESOLVED_CORRECTION_FLAG,
    analyze_message,
)
from app.services.urgency import calculate_urgency
from tests.factories import BANDRA, create_resource

API = "/api/v1"
# Extracts need "medical" at Bandra Station (a local landmark, so no geocoding).
MEDICAL_TEXT = "Medical emergency at Bandra Station, need ambulance immediately."
DADAR_STATION = (19.0176, 72.8433)  # in the local landmark table


async def submit(client, corrections=None):
    body = {"raw_text": MEDICAL_TEXT}
    if corrections is not None:
        body["corrections"] = corrections
    return await client.post(f"{API}/requests/submit", json=body)


async def stored(db_session, request_id: str) -> tuple[CrisisRequest, ReporterCorrection | None]:
    request = await db_session.get(CrisisRequest, request_id)
    correction = await db_session.get(ReporterCorrection, request_id)
    return request, correction


async def test_uncorrected_submit_stores_no_correction(client, db_session):
    response = await submit(client)
    assert response.status_code == 201
    request, correction = await stored(db_session, response.json()["id"])
    assert correction is None and request.need_type == "medical"
    assert CORRECTED_FLAG not in response.json()["extraction"]["flags"]


async def test_need_type_correction_drives_the_columns_and_keeps_the_original(client, db_session):
    original_extraction, original_urgency = analyze_message(MEDICAL_TEXT)
    response = await submit(client, {"need_type": "rescue"})
    assert response.status_code == 201
    body = response.json()
    assert body["extraction"]["need_type"] == "rescue"
    assert CORRECTED_FLAG in body["extraction"]["flags"]

    request, correction = await stored(db_session, body["id"])
    corrected = original_extraction.model_copy(
        update={"need_type": "rescue", "need_type_confidence": CORRECTED_NEED_TYPE_CONFIDENCE}
    )
    rescored = calculate_urgency(MEDICAL_TEXT, corrected)
    assert rescored.score != original_urgency.score  # the need type feeds the score
    assert (request.need_type, request.urgency_level, request.urgency_score) == (
        "rescue",
        rescored.level,
        rescored.score,
    )
    assert (request.latitude, request.longitude) == BANDRA  # location untouched
    assert correction.corrected == {"need_type": "rescue"}
    assert correction.original_extraction["need_type"] == "medical"
    assert correction.original_extraction == original_extraction.model_dump(exclude_none=True)
    assert correction.original_urgency == original_urgency.model_dump(exclude_none=True)


async def test_location_correction_is_resolved_and_matching_uses_it(client, db_session):
    near_dadar = await create_resource(
        db_session, provider_name="Dadar Clinic", latitude=19.0180, longitude=72.8430
    )
    near_dadar_id = str(near_dadar.id)
    response = await submit(client, {"location": "  Dadar Station "})
    assert response.status_code == 201
    request, correction = await stored(db_session, response.json()["id"])
    assert (request.latitude, request.longitude) == DADAR_STATION
    assert request.extraction["location"] == "Dadar Station"
    assert correction.corrected == {"location": "Dadar Station"}
    assert correction.original_extraction["location"] == "Bandra Station"

    matches = (await client.get(f"{API}/requests/{request.id}/matches")).json()["matches"]
    assert matches[0]["resource_id"] == near_dadar_id and matches[0]["distance_km"] < 0.1


async def test_unresolvable_location_is_kept_as_text_without_coordinates(client, db_session):
    # Geocoding is off in tests, so a place outside the landmark table can't be resolved.
    response = await submit(client, {"location": "Behind the old mill, Lane 4"})
    assert response.status_code == 201
    extraction = response.json()["extraction"]
    assert extraction["location"] == "Behind the old mill, Lane 4"
    assert "latitude" not in extraction or extraction["latitude"] is None
    assert UNRESOLVED_CORRECTION_FLAG in extraction["flags"]
    request, _ = await stored(db_session, response.json()["id"])
    assert request.latitude is None and request.longitude is None


async def test_both_fields_corrected(client, db_session):
    response = await submit(client, {"need_type": "food", "location": "Dadar Station"})
    request, correction = await stored(db_session, response.json()["id"])
    assert (request.need_type, request.latitude) == ("food", DADAR_STATION[0])
    assert correction.corrected == {"need_type": "food", "location": "Dadar Station"}


@pytest.mark.parametrize(
    "corrections",
    [
        {},  # nothing corrected
        {"need_type": None, "location": None},
        {"need_type": "fire"},  # not a resource type
        {"need_type": "police"},
        {"location": "   "},  # blank after trimming
        {"location": "x" * 201},
        {"urgency": "U1"},  # not a correctable field
    ],
)
async def test_invalid_corrections_are_422_and_store_nothing(client, db_session, corrections):
    response = await submit(client, corrections)
    assert response.status_code == 422
    assert (await db_session.execute(select(CrisisRequest))).first() is None


async def test_confirmed_and_preview_id_are_gone_from_the_contract(client):
    schema = (await client.get("/openapi.json")).json()["components"]["schemas"]
    assert set(schema["CrisisRequestCreate"]["properties"]) == {
        "raw_text",
        "corrections",
        "client_message_id",  # Phase 8A: the web form's message id (ADR 0030)
    }
    assert set(schema["CrisisMessage"]["properties"]) == {
        "raw_text"
    }  # preview takes no corrections
    need_type = schema["SubmitCorrections"]["properties"]["need_type"]["anyOf"][0]["$ref"]
    assert schema[need_type.split("/")[-1]]["enum"] == [t.value for t in ResourceType]
