# 0033. The Telegram channel: a webhook into intake, answers through the outbox

- **Status:** Accepted
- **Date:** 2026-12-12
- **Gameplan ref:** D7 / Phase 8.3, 8.6

## Context

Reporters in Mumbai use messaging apps more than web forms. Telegram's Bot API is free, needs no
business verification, and can push updates to a webhook. The bot is @samarthansathi_bot. The
API runs on Render's free plan: one instance that sleeps after 15 minutes idle and takes about a
minute to wake.

## Decision

**A webhook, not polling.** `POST /api/v1/channels/telegram/webhook`. At startup, in the
background, the API calls `setWebhook` with that URL (from `PUBLIC_API_URL`), a secret token,
`allowed_updates: ["message", "edited_message"]` and pending updates kept, so updates sent while it slept arrive
once it wakes. A failure is logged and the API serves anyway.

**Settings.** `TELEGRAM_BOT_TOKEN` and `TELEGRAM_WEBHOOK_SECRET`, both or neither; production
refuses to start with one alone, and the secret must be 32–256 characters of `[A-Za-z0-9_-]`
(Telegram's alphabet). Without them the route answers 404 and nothing is sent.
`TELEGRAM_API_BASE` (default `https://api.telegram.org`) lets tests and the local click-through
point at a fake.

**The secret.** Telegram sends it in `X-Telegram-Bot-Api-Secret-Token`; the route compares it in
constant time (`hmac.compare_digest`) and answers 401, having stored nothing, when it is missing
or wrong. The token appears in no log, error or report: httpx's own loggers are set to WARNING
(they log URLs, and the token is in the URL), and transport errors are logged by type only.

**What an update does.** Only private chats; groups and channels, and their edits, are ignored.
A text goes to intake (ADR 0030) with external id `<chat>:<message>` and the chat id as sender, so
a redelivery returns the first request and sends nothing new. The acknowledgement (code, what
happens next, `/status`, the demo notice and "call 112") is written in the same transaction.
`/start` and `/help` explain; `/status` lists this chat's newest 5 reports; `/status CODE` gives
one; `@samarthansathi_bot` suffixes work; any other command gets the help. A text the validator
refuses gets one reply and stores no request. Anything that isn't text asks for text. The first
reply a chat ever gets carries the demo notice. Every answer goes through the outbox (ADR 0032),
so the 200 returns before Telegram is called.

**Edited messages** (amended 2026-12-12, gameplan v1.22). An edit in a private chat isn't read as
a report and changes nothing. The bot answers it once per message (key
`edit:telegram:<chat>:<message>`): it can't read edited messages, so please send the change as a
new message, and a dispatcher will connect it to the report. A second edit of the same message,
or a redelivery, gets no second answer. Edits count toward the per-chat limit. First the edits
were ignored silently; but an edit can carry a correction (a place, a number) that silence would
lose without the reporter knowing, and deciding which text wins isn't worth it in a demo.

**A per-chat limit.** 10 messages a minute per chat (`TELEGRAM_PER_CHAT_PER_MINUTE`), counted on
the rate limiter's clock. Over it nothing is stored, and the chat gets one "too many" reply per
window. The IP limit doesn't apply: every update comes from Telegram's servers.

**Privacy.** Only the chat id is stored (`inbound_messages.sender`, `outbound_messages.recipient`):
no name, username or phone number from the update. No API response returns it.

## Consequences

- A reporter needs no account and no web page; they keep their code in the chat.
- Telegram holds the conversation on its own servers, outside the nightly reset (see
  `privacy.md`).
- A sleeping instance answers late, not never: Telegram retries until a 200.
- Group support, inline buttons and photos are out of scope.

## Alternatives considered

- **Long polling (`getUpdates`):** a loop that keeps the free instance awake around the clock,
  and duplicates on two instances.
- **A library (python-telegram-bot, aiogram):** two methods and four fields are needed; httpx is
  already in use and keeps the fake simple.
- **Storing the username for the dashboard:** not needed to answer, and personal.
