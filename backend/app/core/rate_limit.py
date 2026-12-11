"""
Per-IP rate limits on the write routes of the public demo (gameplan 5.3, ADR 0023), and the
login limits per IP and per email (ADR 0027).

Counts live in this process: right for the single uvicorn worker the demo runs (ADR 0022).
ponytail: in-process counters; with several workers or instances each would count separately, so
move them to a shared store (Postgres or Redis) then.
"""

import math
import time

from fastapi import HTTPException, Request, status

from app.core.config import get_settings

# Every limit counts requests per client IP in one fixed window of this many seconds.
WINDOW_SECONDS = 60

# Preview runs each time a reporter presses Analyse while editing a message: generous, so a real
# reporter rewording a message never meets it, but a script hammering spaCy does.
PREVIEW_PER_MINUTE = 30
# One SOS a minute is normal; ten allows a volunteer typing several in, and stops a flood of rows.
SUBMIT_PER_MINUTE = 10
# A dispatcher working down the queue clicks Dispatch a few times a minute; 30 leaves room for that.
DISPATCH_PER_MINUTE = 30
# Closing, cancelling or marking a duplicate is one click per request, like a dispatch: same budget.
STATUS_PER_MINUTE = 30
# Feedback is a single form per request: ten a minute is more than any person fills in.
FEEDBACK_PER_MINUTE = 10
# Correcting a request's quantity is one click per request, like a status change: same budget.
QUANTITY_PER_MINUTE = 30
# A restock or write-off is one click per resource, like a dispatch: same budget.
STOCK_PER_MINUTE = 30
# Provider and resource forms (create, edit, archive, restore) are typed in by a person, a few a
# minute at most; 20 allows a burst of fixes and stops a script filling the tables.
ADMIN_PER_MINUTE = 20
# A person mistypes a password a few times at most; ten a minute from one address stops a script
# guessing, and with argon2 at ~50 ms a try it also caps the CPU one address can take.
LOGIN_PER_MINUTE = 10
# Failed logins per account, so spreading guesses over many addresses doesn't help either. Only
# failures count, so a script can't lock a real user out by signing in as them; the published demo
# accounts are exempt (DEMO_ACCOUNT_EMAILS), since their passwords are public.
LOGIN_PER_EMAIL_PER_MINUTE = 10
# /health runs a database query, so a flood of it would keep Neon busy. A dashboard checks it at
# most 6 times on load (useStore's HEALTH_MAX_ATTEMPTS, 5 s apart); 30 covers several reloads.
# /health/live (Render's probe, no database) has no limit.
HEALTH_PER_MINUTE = 30
# The public status lookup: a reporter checks a code now and then, so 30 is generous; it is also
# what makes reference codes unguessable (services/reference_codes.py does the arithmetic).
STATUS_LOOKUP_PER_MINUTE = 30
# Messages from one Telegram chat (ADR 0033). Counted per chat, not per IP: every update comes
# from Telegram's servers. A reporter sends a message or two and maybe /status; ten a minute
# stops a script in one chat from filling the queue or running the pipeline in a loop.
TELEGRAM_PER_CHAT_PER_MINUTE = 10
# Messages from one WhatsApp user (ADR 0034), for Telegram's reason: every update comes from
# Meta's servers, so it is counted per sender, not per IP.
WHATSAPP_PER_SENDER_PER_MINUTE = 10
# Meta's webhook verification (GET): Meta calls it once when the callback URL is saved. Ten covers
# retries while setting it up, and stops anyone guessing the verify token in a loop.
WHATSAPP_VERIFY_PER_MINUTE = 10
# A person signs out once; ten covers several tabs, and stops a script revoking in a loop.
LOGOUT_PER_MINUTE = 10
# A tab refreshes once on load and then every 15 minutes; 30 covers many tabs and reloads.
REFRESH_PER_MINUTE = 30


def clock() -> float:
    """The limiter's own clock, so tests can pin or move it without freezing `time.monotonic`
    for the event loop as well."""
    return time.monotonic()


def client_ip(request: Request, trusted_proxy_hops: int) -> str:
    """The caller's address. Behind N trusted proxies, each appends the address it received the
    request from to X-Forwarded-For, so the client is the Nth entry from the right. Entries further
    left were sent by the client itself and could be forged."""
    peer = request.client.host if request.client else "unknown"
    if trusted_proxy_hops <= 0:
        return peer
    forwarded = [
        part.strip()
        for part in request.headers.get("x-forwarded-for", "").split(",")
        if part.strip()
    ]
    if len(forwarded) < trusted_proxy_hops:
        return peer  # the request didn't come through the proxy chain; count the socket peer
    return forwarded[-trusted_proxy_hops]


class RateLimit:
    """A FastAPI dependency: at most `limit` calls per client IP per window, else 429.

    ponytail: fixed window, so a client can make up to 2 × limit calls across a window boundary;
    a sliding window if that ever matters.
    """

    def __init__(self, limit: int, window_seconds: int = WINDOW_SECONDS) -> None:
        self.limit = limit
        self.window_seconds = window_seconds
        self._window = -1
        self._counts: dict[str, int] = {}

    def reset(self) -> None:
        self._window = -1
        self._counts.clear()

    # async: runs on the event loop, never in a thread, so the counter needs no lock.
    async def __call__(self, request: Request) -> None:
        self.hit(client_ip(request, get_settings().TRUSTED_PROXY_HOPS))

    def _current_window(self) -> float:
        """The clock now; a new window drops the old counts, so memory only holds the keys seen
        in this one."""
        now = clock()
        window = int(now // self.window_seconds)
        if window != self._window:
            self._window = window
            self._counts.clear()
        return now

    def hit(self, key: str) -> None:
        """Count one call for `key` (an IP, or an email for the login limit); 429 past the limit.
        Call it on the event loop only."""
        now = self._current_window()
        self._counts[key] = self._counts.get(key, 0) + 1
        if self._counts[key] > self.limit:
            raise self._too_many(now)

    def check(self, key: str) -> None:
        """429 if `key` has used up this window's budget, without counting this call. With
        `count`, for a limit on failures only: check first, count only when the call fails."""
        now = self._current_window()
        if self._counts.get(key, 0) >= self.limit:
            raise self._too_many(now)

    def count(self, key: str) -> None:
        """Count one call for `key` without refusing it; the next `check` does that."""
        self.tally(key)

    def tally(self, key: str) -> int:
        """Count one call for `key` and return this window's count so far, refusing nothing: for
        a caller that answers the excess itself (the Telegram webhook replies once, then stays
        silent). Over the limit when the result is above `limit`."""
        self._current_window()
        self._counts[key] = self._counts.get(key, 0) + 1
        return self._counts[key]

    def _too_many(self, now: float) -> HTTPException:
        return HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=(
                f"Too many requests: this demo allows {self.limit} of these per minute. "
                "Please wait a minute and try again."
            ),
            # Seconds until this window ends and the count starts again.
            headers={
                "Retry-After": str(math.ceil(self.window_seconds - now % self.window_seconds))
            },
        )


preview_limit = RateLimit(PREVIEW_PER_MINUTE)
submit_limit = RateLimit(SUBMIT_PER_MINUTE)
dispatch_limit = RateLimit(DISPATCH_PER_MINUTE)
status_limit = RateLimit(STATUS_PER_MINUTE)
# The two feedback routes share one budget: they are one feature, from the same people.
feedback_limit = RateLimit(FEEDBACK_PER_MINUTE)
quantity_limit = RateLimit(QUANTITY_PER_MINUTE)
stock_limit = RateLimit(STOCK_PER_MINUTE)
# Every provider and resource form shares one budget: one feature, the same people.
admin_limit = RateLimit(ADMIN_PER_MINUTE)
login_limit = RateLimit(LOGIN_PER_MINUTE)
# Keyed by lower(email), not by IP; failures only (check, then count on a failure).
login_email_limit = RateLimit(LOGIN_PER_EMAIL_PER_MINUTE)
refresh_limit = RateLimit(REFRESH_PER_MINUTE)
health_limit = RateLimit(HEALTH_PER_MINUTE)
logout_limit = RateLimit(LOGOUT_PER_MINUTE)
lookup_limit = RateLimit(STATUS_LOOKUP_PER_MINUTE)
# Keyed by Telegram chat id, inside the webhook (tally); not a route dependency.
telegram_chat_limit = RateLimit(TELEGRAM_PER_CHAT_PER_MINUTE)
# Keyed by the WhatsApp sender, inside the webhook (tally); not a route dependency.
whatsapp_sender_limit = RateLimit(WHATSAPP_PER_SENDER_PER_MINUTE)
whatsapp_verify_limit = RateLimit(WHATSAPP_VERIFY_PER_MINUTE)

ALL_LIMITS = (
    preview_limit,
    submit_limit,
    dispatch_limit,
    status_limit,
    feedback_limit,
    quantity_limit,
    stock_limit,
    admin_limit,
    login_limit,
    login_email_limit,
    refresh_limit,
    health_limit,
    logout_limit,
    lookup_limit,
    telegram_chat_limit,
    whatsapp_sender_limit,
    whatsapp_verify_limit,
)
