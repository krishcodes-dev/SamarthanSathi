"""
The WhatsApp channel (gameplan 8.4, 8.6, ADR 0034): Meta's verification, the signature, the
updates (texts, redeliveries, several in one POST, status updates, media, reactions, the words),
the per-sender limit, the sending and Meta's answers, the status messages, and no secret anywhere.
Meta is a fake (httpx.MockTransport); nothing reaches the network.
"""

import hashlib
import hmac
import json
import logging
import time
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from sqlalchemy import func, select

from app.core import config, rate_limit
from app.models.crisis import (
    Channel,
    CrisisRequest,
    InboundMessage,
    MessageKind,
    MessageState,
    OutboundMessage,
    RequestStatus,
)
from app.services import whatsapp
from app.services.conversation import MAX_INBOUND_AGE
from app.services.outbox import Refused, Retry, Sent, sender
from app.services.reporter_messages import (
    DEMO_NOTICE,
    NOT_FOUND,
    STATUS_SENTENCE,
    help_text,
    not_a_need,
    text_only,
    too_many,
)
from app.services.whatsapp import GRAPH_API_VERSION, result_of
from tests.conftest import (
    TEST_GRAPH_API,
    TEST_WA_APP_SECRET,
    TEST_WA_PHONE_ID,
    TEST_WA_TOKEN,
    TEST_WA_VERIFY_TOKEN,
)
from tests.factories import create_request, create_resource

API = "/api/v1"
WEBHOOK = f"{API}/channels/whatsapp/webhook"
USER = "IN.13491208655302741918"  # a business-scoped user id (BSUID)
PHONE = "919876500011"
REPORT = "Need 3 ambulances at Bandra Station"
SECRETS = (TEST_WA_TOKEN, TEST_WA_APP_SECRET, TEST_WA_VERIFY_TOKEN)


def message(
    text: str | None = REPORT,
    *,
    id: str = "wamid.1",
    user: str | None = USER,
    phone: str | None = PHONE,
    **extra,
) -> dict:
    found: dict = {"id": id, "timestamp": str(int(time.time())), "type": "text"}
    if phone is not None:
        found["from"] = phone
    if user is not None:
        found["from_user_id"] = user
    if text is not None:
        found["text"] = {"body": text}
    return {**found, **extra}


def value(*messages: dict, phone_id: str = TEST_WA_PHONE_ID, **extra) -> dict:
    return {
        "messaging_product": "whatsapp",
        "metadata": {"display_phone_number": "15550783881", "phone_number_id": phone_id},
        "contacts": [{"profile": {"name": "Asha"}, "wa_id": PHONE, "user_id": USER}],
        "messages": list(messages),
        **extra,
    }


def payload(*values: dict, entries: int = 1) -> dict:
    """`entries` entries, each with every value as one change."""
    changes = [{"value": v, "field": "messages"} for v in values]
    return {
        "object": "whatsapp_business_account",
        "entry": [{"id": "WABA", "changes": changes} for _ in range(entries)],
    }


def signed(body: bytes, secret: str = TEST_WA_APP_SECRET) -> dict:
    digest = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return {"X-Hub-Signature-256": f"sha256={digest}", "Content-Type": "application/json"}


async def post(anon_client, body: dict) -> httpx.Response:
    raw = json.dumps(body).encode()
    return await anon_client.post(WEBHOOK, content=raw, headers=signed(raw))


async def say(anon_client, *messages: dict) -> httpx.Response:
    return await post(anon_client, payload(value(*messages)))


async def count(db_session, model, **where) -> int:
    return await db_session.scalar(select(func.count()).select_from(model).filter_by(**where))


async def replies(db_session) -> list[str]:
    rows = await db_session.scalars(
        select(OutboundMessage.text)
        .where(OutboundMessage.kind == MessageKind.REPLY)
        .order_by(OutboundMessage.id)
    )
    return list(rows)


# ----- configuration -----


@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_both_routes_are_404_until_configured(anon_client, db_session, method):
    response = await anon_client.request(method, WEBHOOK)
    assert response.status_code == 404
    assert await count(db_session, OutboundMessage) == 0


@pytest.mark.parametrize("left_out", config.WHATSAPP_SETTINGS)
def test_production_refuses_some_settings_without_the_others(monkeypatch, whatsapp_on, left_out):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("JWT_SECRET", "x" * 48)
    monkeypatch.delenv(left_out)
    config.get_settings.cache_clear()
    with pytest.raises(RuntimeError) as refused:
        config.get_settings()
    assert left_out in str(refused.value)
    assert not any(secret in str(refused.value) for secret in SECRETS)


def test_none_of_them_is_fine_and_off(monkeypatch):
    monkeypatch.setenv("ENV", "production")
    monkeypatch.setenv("JWT_SECRET", "x" * 48)
    config.get_settings.cache_clear()
    assert not config.get_settings().whatsapp_enabled
    config.get_settings.cache_clear()


def test_render_lists_the_four_as_secrets():
    render = (Path(__file__).resolve().parents[2] / "render.yaml").read_text()
    for name in config.WHATSAPP_SETTINGS:
        assert f"- key: {name}\n        sync: false" in render


# ----- Meta's verification (GET) -----


def verification(mode="subscribe", token=TEST_WA_VERIFY_TOKEN, challenge="1158201444") -> dict:
    query = {"hub.mode": mode, "hub.verify_token": token, "hub.challenge": challenge}
    return {k: v for k, v in query.items() if v is not None}


async def test_the_right_verify_token_gets_the_challenge_back(anon_client, whatsapp_on):
    response = await anon_client.get(WEBHOOK, params=verification())
    assert response.status_code == 200
    assert response.text == "1158201444"
    assert response.headers["content-type"].startswith("text/plain")


@pytest.mark.parametrize(
    "query",
    [
        verification(token="wrong-token"),
        verification(token=None),
        verification(mode="unsubscribe"),
        verification(mode=None),
    ],
    ids=["wrong-token", "no-token", "wrong-mode", "no-mode"],
)
async def test_anything_else_gets_403(anon_client, whatsapp_on, query):
    response = await anon_client.get(WEBHOOK, params=query)
    assert response.status_code == 403
    assert "1158201444" not in response.text


async def test_verification_is_limited_per_ip(anon_client, whatsapp_on, fresh_rate_limits):
    for _ in range(rate_limit.WHATSAPP_VERIFY_PER_MINUTE):
        await anon_client.get(WEBHOOK, params=verification(token="guess"))
    assert (await anon_client.get(WEBHOOK, params=verification())).status_code == 429


# ----- the signature (POST) -----


async def test_a_valid_signature_is_accepted(anon_client, db_session, whatsapp_on):
    assert (await say(anon_client, message())).status_code == 200
    assert await count(db_session, CrisisRequest) == 1


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"X-Hub-Signature-256": "sha256=" + "0" * 64},
        "other-secret",
        {"X-Hub-Signature-256": "md5=abc"},
    ],
    ids=["missing", "wrong", "signed-with-another-secret", "not-sha256"],
)
async def test_a_missing_or_wrong_signature_is_401_and_stores_nothing(
    anon_client, db_session, whatsapp_on, headers
):
    raw = json.dumps(payload(value(message()))).encode()
    if headers == "other-secret":
        headers = signed(raw, secret="other-secret")
    response = await anon_client.post(WEBHOOK, content=raw, headers=headers)
    assert response.status_code == 401
    assert await count(db_session, CrisisRequest) == 0
    assert await count(db_session, InboundMessage) == 0
    assert await count(db_session, OutboundMessage) == 0


async def test_a_signature_over_another_serialisation_fails(anon_client, db_session, whatsapp_on):
    """Signed as Meta sent it, delivered re-serialised (same JSON, other bytes): refused. The
    check is over the raw bytes, never over a parsed-and-dumped body."""
    body = payload(value(message()))
    original = json.dumps(body, separators=(",", ":")).encode()
    reserialised = json.dumps(body, indent=2).encode()
    assert json.loads(original) == json.loads(reserialised)
    response = await anon_client.post(WEBHOOK, content=reserialised, headers=signed(original))
    assert response.status_code == 401
    assert await count(db_session, CrisisRequest) == 0


async def test_a_signed_body_that_isnt_json_is_ignored(anon_client, whatsapp_on):
    raw = b"not json"
    assert (await anon_client.post(WEBHOOK, content=raw, headers=signed(raw))).status_code == 200


# ----- texts -----


async def test_a_text_makes_one_request_and_one_acknowledgement_sent_to_meta(
    anon_client, db_session, whatsapp_on, whatsapp_outbox
):
    assert (await say(anon_client, message())).status_code == 200
    request = await db_session.scalar(select(CrisisRequest))
    assert request.channel == Channel.WHATSAPP
    inbound = await db_session.scalar(select(InboundMessage))
    assert (inbound.external_id, inbound.sender) == ("wamid.1", PHONE)  # the number, not the BSUID

    (ack,) = await db_session.scalars(select(OutboundMessage))
    assert (ack.kind, ack.key, ack.recipient) == (
        MessageKind.ACKNOWLEDGEMENT,
        f"ack:{request.id}",
        PHONE,
    )
    assert request.reference_code in ack.text
    assert "send status" in ack.text and "/status" not in ack.text
    assert ack.text.endswith(DEMO_NOTICE)

    await sender.run_woken()
    ((url, headers, body),) = whatsapp_outbox.calls
    assert url == f"{TEST_GRAPH_API}/{GRAPH_API_VERSION}/{TEST_WA_PHONE_ID}/messages"
    assert headers["authorization"] == f"Bearer {TEST_WA_TOKEN}"
    assert TEST_WA_TOKEN not in url
    assert body == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "type": "text",
        "text": {"body": ack.text, "preview_url": False},
        "to": PHONE,  # the test number refuses a BSUID recipient (131030)
    }
    await db_session.refresh(ack)
    assert ack.state == MessageState.SENT


async def test_with_a_phone_number_and_a_bsuid_the_reply_goes_to_the_number(
    anon_client, db_session, whatsapp_on, whatsapp_outbox
):
    await say(anon_client, message())
    assert (await db_session.scalar(select(InboundMessage))).sender == PHONE
    await sender.run_woken()
    ((_, _, body),) = whatsapp_outbox.calls
    assert body["to"] == PHONE and "recipient" not in body
    assert USER not in str(body)


async def test_with_only_a_bsuid_the_reply_goes_to_it_as_recipient(
    anon_client, db_session, whatsapp_on, whatsapp_outbox
):
    """A user with a username and no visible number: the BSUID is all there is."""
    await say(anon_client, message(phone=None))
    assert (await db_session.scalar(select(InboundMessage))).sender == USER
    await sender.run_woken()
    ((_, _, body),) = whatsapp_outbox.calls
    assert body["recipient"] == USER and "to" not in body


@pytest.mark.parametrize("phone", [PHONE, None], ids=["phone-number", "bsuid-only"])
async def test_status_finds_the_senders_reports_either_way(
    anon_client, db_session, whatsapp_on, phone
):
    await say(anon_client, message(id="wamid.1", phone=phone))
    await say(anon_client, message("status", id="wamid.2", phone=phone))
    request = await db_session.scalar(select(CrisisRequest))
    (answer,) = await replies(db_session)  # the acknowledgement is another kind
    assert answer == (
        f"Your latest reports, newest first:\n{request.reference_code}: "
        f"{STATUS_SENTENCE[RequestStatus.NEW]}"
    )


async def test_a_redelivery_sends_nothing(anon_client, db_session, whatsapp_on):
    await say(anon_client, message())
    assert (await say(anon_client, message())).status_code == 200
    assert await count(db_session, CrisisRequest) == 1
    assert await count(db_session, OutboundMessage) == 1


async def test_a_refused_text_gets_one_reply_and_no_request(anon_client, db_session, whatsapp_on):
    nonsense = message("hello there")
    await say(anon_client, nonsense)
    await say(anon_client, nonsense)  # redelivered
    assert await replies(db_session) == [f"{not_a_need()}\n\n{DEMO_NOTICE}"]
    assert await count(db_session, CrisisRequest) == 0


async def test_several_messages_in_one_post_are_each_handled(anon_client, db_session, whatsapp_on):
    """Two entries, each with two changes; messages from two users and a status update."""
    other = "IN.99999999999999999999"
    body = payload(
        value(message(id="wamid.a"), message("help", id="wamid.b")),
        value(
            message("Need food for 30 people at Kurla", id="wamid.c", user=other),
            statuses=[{"id": "wamid.out", "status": "delivered", "recipient_id": PHONE}],
        ),
        entries=2,  # the same changes again in a second entry: redeliveries, nothing new
    )
    assert (await post(anon_client, body)).status_code == 200
    assert await count(db_session, CrisisRequest) == 2
    assert await count(db_session, InboundMessage) == 2
    assert await count(db_session, OutboundMessage, kind=MessageKind.ACKNOWLEDGEMENT) == 2
    assert await count(db_session, OutboundMessage, kind=MessageKind.REPLY) == 1  # the help


@pytest.mark.parametrize("state", ["sent", "delivered", "read", "failed", "played"])
async def test_status_updates_about_our_messages_are_ignored(
    anon_client, db_session, whatsapp_on, state
):
    update = value(statuses=[{"id": "wamid.out", "status": state, "recipient_user_id": USER}])
    update.pop("messages")
    assert (await post(anon_client, payload(update))).status_code == 200
    assert await count(db_session, OutboundMessage) == 0


async def test_messages_to_another_number_or_field_are_ignored(
    anon_client, db_session, whatsapp_on
):
    await post(anon_client, payload(value(message(), phone_id="another-number")))
    other_field = payload(value(message()))
    other_field["entry"][0]["changes"][0]["field"] = "account_update"
    await post(anon_client, other_field)
    await post(anon_client, {"object": "page", "entry": []})
    assert await count(db_session, CrisisRequest) == 0
    assert await count(db_session, OutboundMessage) == 0


@pytest.mark.parametrize(
    "extra",
    [
        {"type": "image", "image": {"id": "1", "mime_type": "image/jpeg", "caption": "flood"}},
        {"type": "location", "location": {"latitude": 19.05, "longitude": 72.84}},
        {"type": "audio", "audio": {"id": "2", "voice": True}},
        {"type": "unsupported", "unsupported": {"type": "poll_creation"}},
    ],
    ids=["image", "location", "voice", "unsupported"],
)
async def test_a_message_that_isnt_text_gets_one_reply(anon_client, db_session, whatsapp_on, extra):
    media = message(None, **extra)
    await say(anon_client, media)
    await say(anon_client, media)  # redelivered
    assert await replies(db_session) == [f"{text_only()}\n\n{DEMO_NOTICE}"]
    assert "place" in text_only()
    assert await count(db_session, CrisisRequest) == 0


async def test_a_reaction_gets_no_reply(anon_client, db_session, whatsapp_on):
    reaction = message(None, type="reaction", reaction={"message_id": "wamid.1", "emoji": "👍"})
    assert (await say(anon_client, reaction)).status_code == 200
    assert await count(db_session, OutboundMessage) == 0


async def test_an_edit_if_one_comes_gets_one_reply(anon_client, db_session, whatsapp_on):
    """Meta delivers edits only to Coexistence numbers; one is treated as Telegram's are."""
    await say(anon_client, message())
    edit = {"original_message_id": "wamid.1", "message": {"type": "text", "text": {"body": "x"}}}
    await say(anon_client, message(None, id="wamid.e1", type="edit", edit=edit))
    await say(anon_client, message(None, id="wamid.e2", type="edit", edit=edit))  # edited again
    assert len(await replies(db_session)) == 1
    assert await count(db_session, CrisisRequest) == 1


# ----- the words -----


@pytest.mark.parametrize("word", ["help", "HELP", "Start", "  help  "])
async def test_help_and_start_get_the_help(anon_client, db_session, whatsapp_on, word):
    await say(anon_client, message(word))
    (answer,) = await replies(db_session)
    assert answer == help_text(Channel.WHATSAPP)
    assert "Send status to see your reports, or status CODE" in answer and "/" not in answer
    assert await count(db_session, CrisisRequest) == 0


async def test_status_lists_this_senders_reports(anon_client, db_session, whatsapp_on):
    await say(anon_client, message("Status", id="wamid.0"))
    await say(anon_client, message(id="wamid.1"))
    other = message("Need food for 30 people at Kurla", id="wamid.2", user="IN.9", phone="9199")
    await say(anon_client, other)
    await say(anon_client, message("status", id="wamid.3"))
    inbound = await db_session.scalar(select(InboundMessage).filter_by(sender=PHONE))
    code = await db_session.get(CrisisRequest, inbound.request_id)
    first, second = await replies(db_session)
    assert first.startswith("You haven't sent a report from this chat yet.")
    assert second == (
        f"Your latest reports, newest first:\n{code.reference_code}: "
        f"{STATUS_SENTENCE[RequestStatus.NEW]}"
    )


async def test_status_with_a_code_answers_for_it(anon_client, db_session, whatsapp_on):
    request = await create_request(db_session, status=RequestStatus.IN_PROGRESS)
    typed = request.reference_code.lower().replace("-", "")
    await say(anon_client, message(f"STATUS {typed}", id="wamid.1"))
    await say(anon_client, message("status ZZZZ-ZZZZ", id="wamid.2"))
    first, second = await replies(db_session)
    assert first.startswith(f"{request.reference_code}: Help is on the way.")
    assert second.startswith(NOT_FOUND)


async def test_a_word_inside_a_report_is_still_a_report(anon_client, db_session, whatsapp_on):
    await say(anon_client, message("Need help: 3 ambulances at Bandra Station, status critical"))
    assert await count(db_session, CrisisRequest) == 1


# ----- the per-sender limit (8.6) -----


async def test_over_the_per_sender_limit_nothing_is_stored_and_one_reply_a_window(
    anon_client, db_session, whatsapp_on, fresh_rate_limits
):
    limit = rate_limit.WHATSAPP_PER_SENDER_PER_MINUTE
    for n in range(limit):
        await say(anon_client, message("help", id=f"wamid.h{n}"))
    for n in range(3):  # three over: a report among them
        await say(anon_client, message(id=f"wamid.over{n}"))
    assert (await replies(db_session))[limit:] == [too_many()]
    assert await count(db_session, CrisisRequest) == 0
    await say(
        anon_client, message(id="wamid.x", user="IN.other", phone="9198")
    )  # another sender isn't limited
    assert await count(db_session, CrisisRequest) == 1
    fresh_rate_limits[0] += rate_limit.WINDOW_SECONDS  # the next window
    await say(anon_client, message(id="wamid.next"))
    assert await count(db_session, CrisisRequest) == 2


# ----- Meta's answers -----


def error(code: int, details: str = "") -> dict:
    data = {"messaging_product": "whatsapp", "details": details}
    return {
        "error": {
            "message": f"(#{code})",
            "type": "OAuthException",
            "code": code,
            "error_data": data,
        }
    }


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, {"messages": [{"id": "wamid.x"}]}, Sent()),
        (400, error(131047), Refused("Outside WhatsApp's 24-hour reply window.")),
        (400, error(131030), Refused("This number isn't on the test number's list.")),
        (401, error(190), Refused("WhatsApp refused the access token: it has expired.")),
        (401, error(0), Refused("WhatsApp refused the access token.")),
        (403, error(200), Refused("The access token lacks a permission WhatsApp needs.")),
        (400, error(100), Refused("WhatsApp refused a parameter of the message.")),
        (400, error(131009), Refused("WhatsApp refused a parameter of the message.")),
        (400, error(131026), Refused("WhatsApp couldn't deliver to this number.")),
        (400, error(4242, "Something new"), Refused("WhatsApp refused it (code 4242).")),
        (400, {}, Refused("WhatsApp refused it.")),
        (429, error(130429), Retry("WhatsApp asked to slow down (code 130429).")),
        (400, error(131056), Retry("Too many messages to this reporter just now (code 131056).")),
        (400, error(80007), Retry("WhatsApp asked to slow down (code 80007).")),
        (500, error(131000), Retry("WhatsApp had an unknown error (code 131000).")),
        (503, error(133004), Retry("WhatsApp is temporarily unavailable (code 133004).")),
        (502, {}, Retry("WhatsApp had an error (502).")),
        (429, {}, Retry("WhatsApp had an error (429).")),
    ],
)
def test_each_class_of_answer_maps_to_the_outbox(status, body, expected):
    assert result_of(status, body) == expected


@pytest.mark.parametrize(
    ("raised", "reason"),
    [
        (httpx.ReadTimeout("slow"), "WhatsApp didn't answer in time."),
        (httpx.ConnectError(f"no route to {TEST_WA_TOKEN}"), "Couldn't reach WhatsApp."),
    ],
)
async def test_timeouts_and_network_errors_retry_in_plain_words(raised, reason):
    def fail(request: httpx.Request) -> httpx.Response:
        raise raised

    async with httpx.AsyncClient(transport=httpx.MockTransport(fail)) as client:
        transport = whatsapp.WhatsAppTransport(TEST_WA_TOKEN, TEST_WA_PHONE_ID, "https://x", client)
        assert await transport.send(USER, "hi") == Retry(reason)


async def test_a_refusal_fails_at_once_and_nothing_retries(
    anon_client, db_session, whatsapp_on, whatsapp_outbox
):
    whatsapp_outbox.answers.append((400, error(131047)))
    await say(anon_client, message())
    await sender.run_woken()
    (ack,) = await db_session.scalars(select(OutboundMessage))
    await db_session.refresh(ack)
    assert (ack.state, ack.attempts) == (MessageState.FAILED, 1)
    assert ack.last_error == "Outside WhatsApp's 24-hour reply window."
    assert sender.scheduled() == {}
    assert len(whatsapp_outbox.calls) == 1


async def test_a_rate_limit_retries(anon_client, db_session, whatsapp_on, whatsapp_outbox):
    whatsapp_outbox.answers.append((429, error(130429)))
    await say(anon_client, message())
    await sender.run_woken()
    (ack,) = await db_session.scalars(select(OutboundMessage))
    await db_session.refresh(ack)
    assert (ack.state, ack.attempts) == (MessageState.PENDING, 1)
    assert list(sender.scheduled()) == [ack.id]


# ----- status messages reach a WhatsApp reporter -----


async def whatsapp_request(db_session, **values) -> CrisisRequest:
    request = await create_request(db_session, channel=Channel.WHATSAPP, **values)
    db_session.add(
        InboundMessage(
            channel=Channel.WHATSAPP,
            external_id=f"wamid.{uuid.uuid4().hex}",
            sender=USER,
            request_id=request.id,
        )
    )
    await db_session.commit()
    return request


async def status_messages(db_session, request) -> list[tuple[MessageKind, str, str]]:
    rows = await db_session.scalars(
        select(OutboundMessage).filter_by(request_id=request.id).order_by(OutboundMessage.id)
    )
    return [(r.kind, r.recipient, r.text) for r in rows]


def expected(request, status: RequestStatus) -> tuple[MessageKind, str, str]:
    text = f"Report {request.reference_code}: {STATUS_SENTENCE[status]}"
    return (MessageKind(status.value), USER, text)


async def test_a_dispatch_sends_in_progress_and_fulfilled(client, db_session):
    request = await whatsapp_request(db_session, quantity=2)
    resource = await create_resource(db_session)
    url = f"{API}/requests/{request.id}/dispatch/{resource.id}"
    assert (await client.post(url, params={"quantity": 1})).status_code == 201
    assert (await client.post(url, params={"quantity": 1})).status_code == 201
    assert await status_messages(db_session, request) == [
        expected(request, RequestStatus.IN_PROGRESS),
        expected(request, RequestStatus.FULFILLED),
    ]


@pytest.mark.parametrize("target", [RequestStatus.CANCELLED, RequestStatus.DUPLICATE])
async def test_cancelled_and_duplicate_reach_the_reporter(client, db_session, target):
    request = await whatsapp_request(db_session, quantity=3)
    body: dict = {"status": target.value, "reason": "REASON-TEXT not for the reporter"}
    if target is RequestStatus.DUPLICATE:
        body = {"status": "duplicate", "duplicate_of": str((await create_request(db_session)).id)}
    assert (await client.post(f"{API}/requests/{request.id}/status", json=body)).status_code == 200
    messages = await status_messages(db_session, request)
    assert messages == [expected(request, target)]
    assert "REASON-TEXT" not in messages[0][2]


# ----- no secret anywhere, and the sender never returned -----


async def test_no_secret_reaches_a_log_a_reason_or_a_response(
    anon_client, client, db_session, whatsapp_on, whatsapp_outbox, caplog
):
    caplog.set_level(logging.DEBUG)
    # Were Meta's refusal to echo the token, still nothing of it would be kept: only its code.
    whatsapp_outbox.answers.append((401, error(9999, f"bad token {TEST_WA_TOKEN}")))
    responses = [
        await say(anon_client, message()),
        await anon_client.get(WEBHOOK, params=verification()),
        await anon_client.get(WEBHOOK, params=verification(token="wrong")),
        await anon_client.post(WEBHOOK, content=b"{}", headers={"X-Hub-Signature-256": "x"}),
    ]
    await sender.run_woken()
    request = await db_session.scalar(select(CrisisRequest))
    responses += [
        await client.get(f"{API}/requests/{request.id}"),
        await client.get(f"{API}/requests/{request.id}/messages"),
        await client.get(f"{API}/requests/queue"),
    ]
    stored = [r.last_error or "" for r in await db_session.scalars(select(OutboundMessage))]
    seen = caplog.text + " ".join(r.text for r in responses) + " ".join(stored)
    assert "WhatsApp refused it (code 9999)." in stored
    for secret in SECRETS:
        assert secret not in seen
    # The reporter's id is never returned or logged.
    returned = " ".join(r.text for r in responses)
    for reporter in (USER, PHONE):
        assert reporter not in returned and reporter not in caplog.text


async def test_the_send_url_never_carries_the_token(whatsapp_outbox):
    await whatsapp_outbox.transport().send(USER, "hi")
    ((url, headers, _),) = whatsapp_outbox.calls
    assert TEST_WA_TOKEN not in url and headers["authorization"] == f"Bearer {TEST_WA_TOKEN}"


# ----- the rest of the edges -----


async def test_an_answer_that_isnt_json_is_still_read():
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(502, content=b"<html>"))
    ) as client:
        transport = whatsapp.WhatsAppTransport(TEST_WA_TOKEN, TEST_WA_PHONE_ID, "https://x", client)
        assert await transport.send(USER, "hi") == Retry("WhatsApp had an error (502).")


async def test_a_message_without_a_sender_or_an_id_is_ignored(anon_client, db_session, whatsapp_on):
    no_sender = message(user=None)
    no_sender.pop("from")
    no_id = message()
    no_id.pop("id")
    assert (await say(anon_client, no_sender, no_id)).status_code == 200
    assert await count(db_session, CrisisRequest) == 0
    assert await count(db_session, OutboundMessage) == 0


async def test_the_same_id_with_another_text_is_ignored(
    anon_client, db_session, whatsapp_on, caplog
):
    await say(anon_client, message())
    await say(anon_client, message("Need food for 9 people at Kurla"))
    assert await count(db_session, CrisisRequest) == 1
    assert await count(db_session, OutboundMessage) == 1
    assert "arrived again with another text" in caplog.text


def test_the_access_log_never_carries_the_verify_token(capsys):
    """Meta's verification puts the verify token in the URL; uvicorn's access log records the URL
    (found in the local click-through). The filter blanks it, and only it."""
    from app.utils.logger import configure_logging

    configure_logging()
    path = (
        f"/api/v1/channels/whatsapp/webhook?hub.mode=subscribe"
        f"&hub.verify_token={TEST_WA_VERIFY_TOKEN}&hub.challenge=42"
    )
    access = logging.getLogger("uvicorn.access")
    # As uvicorn logs it: '%s - "%s %s HTTP/%s" %d' with these arguments.
    access.info('%s - "%s %s HTTP/%s" %d', "127.0.0.1:5000", "GET", path, "1.1", 200)
    access.info(f"GET {path}")  # an already-formatted message too
    printed = capsys.readouterr().out
    assert TEST_WA_VERIFY_TOKEN not in printed
    assert printed.count("hub.verify_token=<redacted>&hub.challenge=42") == 2


# ----- old messages (the replay cutoff, ADR 0035) -----


def sent_ago(delta: timedelta, **extra) -> dict:
    return message(timestamp=str(int(time.time() - delta.total_seconds())), **extra)


async def test_a_message_older_than_the_cutoff_is_ignored(
    anon_client, db_session, whatsapp_on, caplog
):
    caplog.set_level(logging.INFO)
    response = await say(anon_client, sent_ago(MAX_INBOUND_AGE + timedelta(minutes=1)))
    assert response.status_code == 200
    assert await count(db_session, CrisisRequest) == 0
    assert await count(db_session, InboundMessage) == 0
    assert await count(db_session, OutboundMessage) == 0
    (line,) = [r.getMessage() for r in caplog.records if "older than" in r.getMessage()]
    assert PHONE not in line and USER not in line and REPORT not in line and "whatsapp" in line


async def test_a_message_just_under_the_cutoff_is_handled(anon_client, db_session, whatsapp_on):
    await say(anon_client, sent_ago(timedelta(days=6, hours=23)))
    assert await count(db_session, CrisisRequest) == 1


@pytest.mark.parametrize("timestamp", [None, "", "soon"], ids=["none", "empty", "not-a-number"])
async def test_a_message_without_a_readable_timestamp_is_handled_as_before(
    anon_client, db_session, whatsapp_on, timestamp
):
    body = message(timestamp=timestamp)
    if timestamp is None:
        del body["timestamp"]
    await say(anon_client, body)
    assert await count(db_session, CrisisRequest) == 1
