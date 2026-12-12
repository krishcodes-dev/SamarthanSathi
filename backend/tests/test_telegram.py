"""
The Telegram channel (gameplan 8.3, ADR 0033): the webhook's secret, reports and their
acknowledgement, redeliveries, refused texts, commands, what is ignored, the per-chat limit, the
settings, the transport's answers, webhook registration, and no token in any log.

The concurrent deliveries, and the webhook not waiting for the send, are in
test_telegram_concurrency.py: they need committed rows.
"""

import logging
import time
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.core import config, rate_limit
from app.core.config import Settings, check_telegram
from app.main import startup_jobs
from app.models.crisis import (
    Channel,
    CrisisRequest,
    InboundMessage,
    MessageKind,
    MessageState,
    OutboundMessage,
    RequestStatus,
)
from app.services import telegram
from app.services.conversation import MAX_INBOUND_AGE
from app.services.outbox import Refused, Retry, Sent, sender
from app.services.reporter_messages import (
    DEMO_NOTICE,
    NOT_FOUND,
    edit_not_read,
    help_text,
    not_a_need,
    text_only,
    too_many,
)
from app.services.telegram import TelegramTransport, register_webhook, result_of
from tests.conftest import (
    TEST_BOT_TOKEN,
    TEST_TELEGRAM_API,
    TEST_WEBHOOK_SECRET,
)
from tests.factories import create_request

API = "/api/v1"
WEBHOOK = f"{API}/channels/telegram/webhook"
SECRET = {"X-Telegram-Bot-Api-Secret-Token": TEST_WEBHOOK_SECRET}
CHAT = 777000111
REPORT = "Need 3 ambulances at Bandra Station"


def update(text: str | None = REPORT, *, message_id: int = 1, chat: int = CHAT, **extra) -> dict:
    message: dict = {
        "message_id": message_id,
        "date": int(time.time()),
        "chat": {"id": chat, "type": extra.pop("chat_type", "private"), "first_name": "Asha"},
        "from": {"id": chat, "is_bot": False, "first_name": "Asha", "username": "asha_m"},
        **extra,
    }
    if text is not None:
        message["text"] = text
    return {"update_id": 10_000 + message_id, "message": message}


async def post(anon_client, body: dict, headers: dict | None = SECRET) -> httpx.Response:
    return await anon_client.post(WEBHOOK, json=body, headers=headers or {})


async def count(db_session, model, **where) -> int:
    return await db_session.scalar(select(func.count()).select_from(model).filter_by(**where))


async def replies(db_session) -> list[str]:
    rows = await db_session.scalars(
        select(OutboundMessage.text)
        .where(OutboundMessage.kind == MessageKind.REPLY)
        .order_by(OutboundMessage.id)
    )
    return list(rows)


# ----- the webhook's door -----


@pytest.mark.parametrize(
    "headers",
    [None, {"X-Telegram-Bot-Api-Secret-Token": "wrong-" + TEST_WEBHOOK_SECRET}],
    ids=["no-secret", "wrong-secret"],
)
async def test_without_the_secret_it_is_401_and_nothing_is_stored(
    anon_client, db_session, telegram_on, headers
):
    response = await post(anon_client, update(), headers=headers)
    assert response.status_code == 401
    assert await count(db_session, CrisisRequest) == 0
    assert await count(db_session, OutboundMessage) == 0


async def test_with_the_channel_off_the_webhook_is_404(anon_client, db_session):
    response = await post(anon_client, update())
    assert response.status_code == 404
    assert await count(db_session, CrisisRequest) == 0


async def test_a_body_that_isnt_an_update_is_ignored(anon_client, db_session, telegram_on):
    for body in ({"not": "an update"}, {"update_id": 1}):
        assert (await post(anon_client, body)).status_code == 200
    raw = await anon_client.post(WEBHOOK, content=b"not json", headers=SECRET)
    assert raw.status_code == 200
    assert await count(db_session, OutboundMessage) == 0


# ----- a report -----


async def test_a_report_makes_one_request_and_one_acknowledgement(
    anon_client, db_session, telegram_on, outbox
):
    response = await post(anon_client, update())
    assert response.status_code == 200 and response.json() == {"ok": True}
    # The webhook answered before anything was sent: the send waits for the sender.
    assert outbox.sent == []

    request = await db_session.scalar(select(CrisisRequest))
    assert request.channel is Channel.TELEGRAM and request.raw_text == REPORT
    inbound = await db_session.scalar(select(InboundMessage))
    assert (inbound.external_id, inbound.sender) == (f"{CHAT}:1", str(CHAT))
    (ack,) = await db_session.scalars(select(OutboundMessage))
    assert (ack.kind, ack.key, ack.request_id) == (
        MessageKind.ACKNOWLEDGEMENT,
        f"ack:{request.id}",
        request.id,
    )

    await sender.run_woken()
    ((chat, text),) = outbox.sent
    assert chat == str(CHAT)  # stored as text; Telegram takes chat_id as a string too
    assert request.reference_code in text and "/status" in text and DEMO_NOTICE in text
    assert "parse_mode" not in outbox.calls[0][1]  # plain text
    await db_session.refresh(ack)
    assert ack.state is MessageState.SENT


async def test_only_the_chat_id_is_kept_about_the_sender(anon_client, db_session, telegram_on):
    await post(anon_client, update())
    inbound = await db_session.scalar(select(InboundMessage))
    stored = {c.name: getattr(inbound, c.key) for c in InboundMessage.__table__.columns}
    assert "Asha" not in str(stored) and "asha_m" not in str(stored)


async def test_the_chat_id_never_appears_in_an_api_response(
    anon_client, client, db_session, telegram_on
):
    await post(anon_client, update())
    request = await db_session.scalar(select(CrisisRequest))
    for path in ("", "/messages", "/events", "/dispatches"):
        response = await client.get(f"{API}/requests/{request.id}{path}")
        assert response.status_code == 200
        assert str(CHAT) not in response.text, path
    assert str(CHAT) not in (await client.get(f"{API}/requests/queue")).text
    detail = (await client.get(f"{API}/requests/{request.id}")).json()
    assert detail["channel"] == "telegram"


async def test_the_same_update_again_makes_nothing_new(anon_client, db_session, telegram_on):
    for _ in range(3):
        assert (await post(anon_client, update())).status_code == 200
    assert await count(db_session, CrisisRequest) == 1
    assert await count(db_session, OutboundMessage) == 1


async def test_a_refused_text_gets_one_reply_and_no_request(anon_client, db_session, telegram_on):
    for _ in range(2):  # the second is Telegram's redelivery
        assert (await post(anon_client, update("hello there"))).status_code == 200
    assert await count(db_session, CrisisRequest) == 0
    assert await replies(db_session) == [f"{not_a_need()}\n\n{DEMO_NOTICE}"]  # its first reply


async def test_anything_but_text_gets_asked_for_text(anon_client, db_session, telegram_on):
    photo = update(None, photo=[{"file_id": "x", "width": 1, "height": 1}])
    location = update(None, message_id=2, location={"latitude": 19.05, "longitude": 72.84})
    for body in (photo, location):
        assert (await post(anon_client, body)).status_code == 200
    assert await replies(db_session) == [f"{text_only()}\n\n{DEMO_NOTICE}", text_only()]
    assert await count(db_session, CrisisRequest) == 0


@pytest.mark.parametrize(
    "body",
    [
        {"update_id": 1, "edited_message": update(chat_type="group")["message"]},
        update(chat_type="group"),
        update(chat_type="supergroup"),
        {"update_id": 2, "channel_post": update()["message"]},
    ],
    ids=["edited-in-a-group", "group", "supergroup", "channel"],
)
async def test_groups_and_channels_and_their_edits_are_ignored(
    anon_client, db_session, telegram_on, body
):
    assert (await post(anon_client, body)).status_code == 200
    assert await count(db_session, CrisisRequest) == 0
    assert await count(db_session, OutboundMessage) == 0


def edited(text: str = REPORT, message_id: int = 1, update_id: int = 50) -> dict:
    return {
        "update_id": update_id,
        "edited_message": update(text, message_id=message_id)["message"],
    }


async def test_an_edit_gets_one_reply_and_changes_nothing(anon_client, db_session, telegram_on):
    await post(anon_client, update(REPORT))
    request = await db_session.scalar(select(CrisisRequest))
    raw_text, status = request.raw_text, request.status

    assert (await post(anon_client, edited("Need 5 ambulances at Kurla"))).status_code == 200
    assert await replies(db_session) == [edit_not_read()]
    assert "send the change as a new message" in edit_not_read()
    await db_session.refresh(request)
    assert (request.raw_text, request.status) == (raw_text, status)
    assert await count(db_session, CrisisRequest) == 1
    assert await count(db_session, InboundMessage) == 1


async def test_a_second_edit_or_a_redelivery_gets_no_second_reply(
    anon_client, db_session, telegram_on
):
    await post(anon_client, edited("first edit", update_id=50))
    await post(anon_client, edited("first edit", update_id=50))  # Telegram redelivers it
    await post(anon_client, edited("second edit", update_id=51))  # the same message again
    assert await replies(db_session) == [f"{edit_not_read()}\n\n{DEMO_NOTICE}"]
    await post(anon_client, edited("another message", message_id=2, update_id=52))
    assert len(await replies(db_session)) == 2  # one per message
    assert await count(db_session, CrisisRequest) == 0


async def test_edits_count_toward_the_per_chat_limit(
    anon_client, db_session, telegram_on, fresh_rate_limits
):
    limit = rate_limit.TELEGRAM_PER_CHAT_PER_MINUTE
    for n in range(1, limit + 1):
        await post(anon_client, edited(message_id=n, update_id=n))
    await post(anon_client, update("/help", message_id=limit + 1))
    assert (await replies(db_session))[limit:] == [too_many()]


# ----- old updates (the replay cutoff, ADR 0035) -----

OVER_THE_CUTOFF = int((MAX_INBOUND_AGE + timedelta(minutes=1)).total_seconds())
UNDER_THE_CUTOFF = int(timedelta(days=6, hours=23).total_seconds())


def aged(seconds: int, edit: bool = False) -> dict:
    """An update sent `seconds` ago; an edit carries the old date and an edit_date that old."""
    body = update(date=int(time.time()) - seconds - (60 if edit else 0))
    if edit:
        body["message"]["edit_date"] = int(time.time()) - seconds
        body = {"update_id": 60, "edited_message": body["message"]}
    return body


@pytest.mark.parametrize("edit", [False, True], ids=["date", "edit_date"])
async def test_an_update_older_than_the_cutoff_is_ignored(
    anon_client, db_session, telegram_on, caplog, edit
):
    caplog.set_level(logging.INFO)
    response = await post(anon_client, aged(OVER_THE_CUTOFF, edit=edit))
    assert response.status_code == 200 and response.json() == {"ok": True}
    assert await count(db_session, CrisisRequest) == 0
    assert await count(db_session, InboundMessage) == 0
    assert await count(db_session, OutboundMessage) == 0
    (line,) = [r.getMessage() for r in caplog.records if "older than" in r.getMessage()]
    assert str(CHAT) not in line and REPORT not in line and "telegram" in line


async def test_an_edit_of_an_old_message_made_recently_is_read_as_an_edit(
    anon_client, db_session, telegram_on
):
    body = aged(0, edit=True)
    body["edited_message"]["date"] = int(time.time()) - OVER_THE_CUTOFF
    await post(anon_client, body)
    assert await replies(db_session) == [f"{edit_not_read()}\n\n{DEMO_NOTICE}"]


@pytest.mark.parametrize("edit", [False, True], ids=["date", "edit_date"])
async def test_an_update_just_under_the_cutoff_is_handled(
    anon_client, db_session, telegram_on, edit
):
    await post(anon_client, aged(UNDER_THE_CUTOFF, edit=edit))
    if edit:
        assert await replies(db_session) == [f"{edit_not_read()}\n\n{DEMO_NOTICE}"]
    else:
        assert await count(db_session, CrisisRequest) == 1


async def test_an_update_without_a_date_is_handled_as_before(anon_client, db_session, telegram_on):
    body = update()
    del body["message"]["date"]
    await post(anon_client, body)
    assert await count(db_session, CrisisRequest) == 1


# ----- commands -----


@pytest.mark.parametrize("text", ["/start", "/help", "/help@samarthansathi_bot", "/unknown"])
async def test_start_help_and_unknown_commands_answer_with_the_help(
    anon_client, db_session, telegram_on, text
):
    assert (await post(anon_client, update(text))).status_code == 200
    assert await replies(db_session) == [help_text()]
    assert DEMO_NOTICE in help_text()
    assert await count(db_session, CrisisRequest) == 0


async def test_status_lists_this_chats_reports_newest_first(anon_client, db_session, telegram_on):
    assert (await post(anon_client, update("/status"))).status_code == 200
    await post(anon_client, update(REPORT, message_id=2))
    await post(anon_client, update("Need drinking water for 20 people at Dadar", message_id=3))
    await post(anon_client, update(REPORT, message_id=4, chat=CHAT + 1))  # another chat's
    await post(anon_client, update("/status@samarthansathi_bot", message_id=5))
    codes = list(
        await db_session.scalars(
            select(CrisisRequest.reference_code)
            .join(InboundMessage)
            .where(InboundMessage.sender == str(CHAT))
            .order_by(CrisisRequest.created_at.desc(), CrisisRequest.id)
        )
    )
    first, listing = await replies(db_session)
    assert first.startswith("You haven't sent a report from this chat yet.")
    assert listing.splitlines() == [
        "Your latest reports, newest first:",
        *(f"{code}: Received, waiting for a dispatcher." for code in codes),
    ]


async def test_status_with_a_code_answers_for_that_code(anon_client, db_session, telegram_on):
    request = await create_request(db_session)  # any channel's code works, as on the site
    typed = request.reference_code.lower().replace("-", "")
    await post(anon_client, update(f"/status {typed}"))
    await post(anon_client, update("/status ZZZZ-ZZZZ", message_id=2))
    await post(anon_client, update("/status not-a-code", message_id=3))
    assert await replies(db_session) == [
        f"{request.reference_code}: Received, waiting for a dispatcher.\n\n{DEMO_NOTICE}",
        NOT_FOUND,
        NOT_FOUND,
    ]


def test_commands_are_read_with_or_without_the_bots_name():
    assert telegram.command("/status K7M2-9QXA") == ("/status", "K7M2-9QXA")
    assert telegram.command("/Status@SamarthanSathi_bot  K7M2") == ("/status", "K7M2")
    assert telegram.command("/help@another_bot") is None
    assert telegram.command("Need help /now") is None


# ----- the per-chat limit (8.6) -----


async def test_over_the_per_chat_limit_nothing_is_stored_and_one_reply_a_window(
    anon_client, db_session, telegram_on, fresh_rate_limits
):
    limit = rate_limit.TELEGRAM_PER_CHAT_PER_MINUTE
    for n in range(1, limit + 1):
        assert (await post(anon_client, update("/help", message_id=n))).status_code == 200
    for n in range(limit + 1, limit + 4):  # three over: a report among them
        assert (await post(anon_client, update(REPORT, message_id=n))).status_code == 200
    assert await count(db_session, CrisisRequest) == 0
    assert (await replies(db_session))[limit:] == [too_many()]
    # Another chat isn't limited.
    await post(anon_client, update("/help", message_id=99, chat=CHAT + 1))
    assert len(await replies(db_session)) == limit + 2
    # The next window starts afresh.
    fresh_rate_limits[0] += rate_limit.WINDOW_SECONDS
    await post(anon_client, update(REPORT, message_id=100))
    assert await count(db_session, CrisisRequest) == 1


def test_the_per_chat_limit_has_a_named_value():
    assert rate_limit.telegram_chat_limit.limit == rate_limit.TELEGRAM_PER_CHAT_PER_MINUTE == 10


# ----- settings -----


def settings(**values) -> Settings:
    return Settings(DATABASE_URL="postgresql://localhost/x", **values)


@pytest.mark.parametrize(
    "values",
    [{"TELEGRAM_BOT_TOKEN": "1:abc"}, {"TELEGRAM_WEBHOOK_SECRET": TEST_WEBHOOK_SECRET}],
    ids=["token-only", "secret-only"],
)
def test_production_refuses_one_telegram_value_without_the_other(values):
    with pytest.raises(RuntimeError, match="both TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET"):
        check_telegram(settings(ENV="production", **values))
    check_telegram(settings(**values))  # elsewhere the channel just stays off
    assert not settings(**values).telegram_enabled


@pytest.mark.parametrize(
    "secret", ["short", "x" * 31, "has space" + "x" * 30, "dots.are.not.allowed" + "x" * 20]
)
def test_the_secret_must_be_one_telegram_accepts(secret):
    with pytest.raises(RuntimeError, match="32 to 256") as excinfo:
        check_telegram(settings(TELEGRAM_BOT_TOKEN="1:abc", TELEGRAM_WEBHOOK_SECRET=secret))
    assert secret not in str(excinfo.value)


def test_both_values_turn_the_channel_on():
    both = settings(TELEGRAM_BOT_TOKEN="1:abc", TELEGRAM_WEBHOOK_SECRET=TEST_WEBHOOK_SECRET)
    check_telegram(both)
    assert both.telegram_enabled
    assert settings().TELEGRAM_API_BASE == "https://api.telegram.org"


def test_render_yaml_declares_the_two_secrets_unsynced_and_the_public_url():
    text = (config.ENV_FILE.parents[1] / "render.yaml").read_text()
    for key in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_WEBHOOK_SECRET"):
        assert f"- key: {key}\n        sync: false" in text
    assert "- key: PUBLIC_API_URL\n        value: https://api.samarthansathi.krishcodes.dev" in text


# ----- the transport -----


@pytest.mark.parametrize(
    ("status", "body", "expected"),
    [
        (200, {"ok": True}, Sent()),
        (429, {"parameters": {"retry_after": 12}}, Retry("Telegram asked to slow down.", 12.0)),
        (429, {}, Retry("Telegram asked to slow down.")),
        (502, {}, Retry("Telegram had an error (502).")),
        (403, {"description": "Forbidden: bot was blocked by the user"}, None),
        (
            400,
            {"description": "Bad Request: chat not found"},
            Refused("Telegram refused it: Bad Request: chat not found"),
        ),
        (400, {}, Refused("Telegram refused it.")),
    ],
)
def test_what_each_answer_means(status, body, expected):
    if expected is None:
        expected = Refused("The reporter has blocked the bot.")
    assert result_of(status, body) == expected


async def test_timeouts_and_unreachable_are_retried():
    def timeout(request):
        raise httpx.ReadTimeout("slow", request=request)

    def unreachable(request):
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    for handler, reason in [
        (timeout, "Telegram didn't answer in time."),
        (unreachable, "Couldn't reach Telegram."),
    ]:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            transport = TelegramTransport(TEST_BOT_TOKEN, TEST_TELEGRAM_API, client)
            assert await transport.send("1", "hi") == Retry(reason)


async def test_the_webhook_is_registered_with_the_secret_and_pending_updates_kept(
    fake_telegram, caplog
):
    caplog.set_level(logging.DEBUG)
    url = telegram.webhook_url("https://api.example.dev/", "/api/v1")
    await register_webhook(fake_telegram.transport(), url, TEST_WEBHOOK_SECRET)
    ((method, payload),) = fake_telegram.calls
    assert method == "setWebhook"
    assert payload == {
        "url": "https://api.example.dev/api/v1/channels/telegram/webhook",
        "secret_token": TEST_WEBHOOK_SECRET,
        "allowed_updates": ["message", "edited_message"],
        "drop_pending_updates": False,
    }
    assert "Telegram webhook registered at https://api.example.dev" in caplog.text
    assert TEST_BOT_TOKEN not in caplog.text


async def test_a_failed_registration_is_logged_without_the_token_and_raises_nothing(
    fake_telegram, caplog
):
    caplog.set_level(logging.DEBUG)
    fake_telegram.answers = [(401, {"ok": False, "description": "Unauthorized"})]
    await register_webhook(fake_telegram.transport(), "https://x.dev/hook", TEST_WEBHOOK_SECRET)

    def down(request):
        raise httpx.ConnectError(f"cannot reach {request.url}", request=request)

    async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as client:
        transport = TelegramTransport(TEST_BOT_TOKEN, TEST_TELEGRAM_API, client)
        await register_webhook(transport, "https://x.dev/hook", TEST_WEBHOOK_SECRET)
    assert "Telegram webhook not registered: Telegram refused it (401): Unauthorized" in caplog.text
    assert "Telegram webhook not registered: Couldn't reach Telegram (ConnectError)" in caplog.text
    assert TEST_BOT_TOKEN not in caplog.text and "/bot" not in caplog.text


async def test_no_token_in_any_log_line_error_or_response(
    anon_client, client, db_session, telegram_on, outbox, caplog
):
    """A whole conversation, with a failed send, logged at DEBUG: the token appears nowhere."""
    caplog.set_level(logging.DEBUG)
    outbox.answers = [(403, {"ok": False, "description": "Forbidden: bot was blocked by the user"})]
    responses = [await post(anon_client, update())]
    responses.append(await post(anon_client, update("/status", message_id=2)))
    await sender.run_woken()
    request = await db_session.scalar(select(CrisisRequest))
    responses.append(await client.get(f"{API}/requests/{request.id}/messages"))
    stored = list(await db_session.scalars(select(OutboundMessage.last_error)))
    assert "The reporter has blocked the bot." in stored
    everything = caplog.text + " ".join(r.text for r in responses) + str(stored)
    assert TEST_BOT_TOKEN not in everything and "/bot" not in everything
    assert logging.getLogger("httpx").level == logging.WARNING  # its request log names the URL


# ----- the dashboard's view of the messages -----


async def test_the_request_page_lists_its_messages_without_the_recipient(
    anon_client, client, db_session, telegram_on, outbox
):
    await post(anon_client, update())
    await sender.run_woken()
    request = await db_session.scalar(select(CrisisRequest))
    response = await client.get(f"{API}/requests/{request.id}/messages")
    assert response.status_code == 200
    (item,) = response.json()
    assert set(item) == {
        "id",
        "kind",
        "channel",
        "state",
        "created_at",
        "sent_at",
        "attempts",
        "last_error",
    }
    assert (item["kind"], item["state"], item["channel"]) == ("acknowledgement", "sent", "telegram")
    assert (await client.get(f"{API}/requests/{request.id}/messages")).status_code == 200


async def test_a_web_request_has_no_messages(client, db_session):
    request = await create_request(db_session)
    assert (await client.get(f"{API}/requests/{request.id}/messages")).json() == []


# ----- the rest of the edges -----


async def test_a_merged_report_says_so_in_status(anon_client, db_session, telegram_on):
    original = await create_request(db_session, status=RequestStatus.IN_PROGRESS)
    duplicate = await create_request(
        db_session, status=RequestStatus.DUPLICATE, duplicate_of=original.id
    )
    await post(anon_client, update(f"/status {duplicate.reference_code}"))
    (answer,) = await replies(db_session)
    assert answer.startswith(
        f"{duplicate.reference_code}: Merged with another report of the same need. "
        "Help is on the way."
    )
    assert original.reference_code not in answer


async def test_the_same_message_id_with_another_text_is_ignored(
    anon_client, db_session, telegram_on, caplog
):
    await post(anon_client, update(REPORT))
    response = await post(anon_client, update("Need food for 9 people at Kurla"))
    assert response.status_code == 200
    assert await count(db_session, CrisisRequest) == 1
    assert await count(db_session, OutboundMessage) == 1  # just the acknowledgement
    assert "arrived again with another text" in caplog.text


async def test_an_answer_that_isnt_json_is_still_read(fake_telegram):
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(502, content=b"<html>"))
    ) as client:
        transport = TelegramTransport(TEST_BOT_TOKEN, TEST_TELEGRAM_API, client)
        assert await transport.send("1", "hi") == Retry("Telegram had an error (502).")
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(lambda r: httpx.Response(400, json=["a list"]))
    ) as client:
        transport = TelegramTransport(TEST_BOT_TOKEN, TEST_TELEGRAM_API, client)
        assert await transport.send("1", "hi") == Refused("Telegram refused it.")


async def test_startup_registers_the_webhook_then_sweeps(
    db_session, fake_telegram, telegram_on, monkeypatch, caplog
):
    caplog.set_level(logging.INFO)
    swept = []
    monkeypatch.setattr(sender, "sweep", lambda: _record(swept))
    monkeypatch.setenv("PUBLIC_API_URL", "https://api.example.dev")
    config.get_settings.cache_clear()
    await startup_jobs(config.get_settings(), fake_telegram.transport())
    assert [m for m, _ in fake_telegram.calls] == ["setWebhook"] and swept == [1]

    monkeypatch.delenv("PUBLIC_API_URL")
    config.get_settings.cache_clear()
    await startup_jobs(config.get_settings(), fake_telegram.transport())
    assert "PUBLIC_API_URL isn't set" in caplog.text and swept == [1, 1]

    async def broken() -> None:
        raise ConnectionError("database down")

    monkeypatch.setattr(sender, "sweep", broken)
    await startup_jobs(config.get_settings(), None)  # logged, never raised
    assert "Outbox: startup sweep failed (ConnectionError)" in caplog.text


async def _record(calls: list) -> None:
    calls.append(1)
