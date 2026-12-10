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
# The same budget per account, so spreading guesses over many addresses doesn't help either. The
# demo accounts are shared by every visitor: ten a minute is far above their real use.
LOGIN_PER_EMAIL_PER_MINUTE = 10
# A tab refreshes once on load and then every 15 minutes; 30 covers many tabs and reloads.
REFRESH_PER_MINUTE = 30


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

    def hit(self, key: str) -> None:
        """Count one call for `key` (an IP, or an email for the login limit); 429 past the limit.
        Call it on the event loop only."""
        now = time.monotonic()
        window = int(now // self.window_seconds)
        if window != self._window:
            # A new window: drop the old counts, so memory only holds the keys seen in this one.
            self._window = window
            self._counts.clear()
        self._counts[key] = self._counts.get(key, 0) + 1
        if self._counts[key] > self.limit:
            raise HTTPException(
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
login_email_limit = RateLimit(LOGIN_PER_EMAIL_PER_MINUTE)  # keyed by lower(email), not by IP
refresh_limit = RateLimit(REFRESH_PER_MINUTE)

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
)
