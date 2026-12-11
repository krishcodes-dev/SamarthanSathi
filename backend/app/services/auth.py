"""
Passwords and tokens (gameplan 7.1, ADR 0027): pure functions, no database and no request.

Hashing is slow on purpose and blocks its thread: routes call `hash_password` and
`verify_password` through a threadpool, never on the event loop.
"""

import hashlib
import secrets
import threading
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import cache

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from app.models.user import Role

# argon2id at OWASP's minimum (Password Storage Cheat Sheet): 19 MiB, 2 passes, 1 lane. The
# library's default of 64 MiB would let a handful of simultaneous logins use up Render Free's
# 512 MB, which also holds the spaCy model.
ARGON2_MEMORY_KIB = 19 * 1024
ARGON2_TIME_COST = 2  # passes over that memory
ARGON2_PARALLELISM = 1  # lanes: one, so a hash uses one CPU of the single free instance
# At most this many hashes run at once: 2 × 19 MiB; further logins wait their turn (in their
# thread). The rate limits alone don't bound it: many IPs can log in at the same moment. CI's
# docker job fires more logins than this at once and checks the memory peak.
MAX_CONCURRENT_HASHES = 2

# The seeded demo accounts (seed_resources.DEMO_ACCOUNTS). Their passwords are published on the
# landing page, so there is nothing to guess: the per-email login limit skips them (the per-IP
# limit still applies), and a script can't lock visitors out of the shared demo.
DEMO_ACCOUNT_EMAILS = frozenset({"admin@samarthansathi.demo", "dispatcher@samarthansathi.demo"})

# An access token lives this long: short, because it can't be revoked (it isn't looked up).
ACCESS_TOKEN_TTL = timedelta(minutes=15)
# A refresh token lives this long, so a dispatcher signs in about once a week (the nightly demo
# reset ends every session sooner).
REFRESH_TOKEN_TTL = timedelta(days=7)
# A rotated refresh token presented again this soon after its rotation gets a new pair in the same
# family instead of revoking it: two tabs (or a reload mid-refresh) send the same cookie within a
# second or two of each other. A stolen token replayed this soon isn't caught (ADR 0027).
REFRESH_REUSE_GRACE = timedelta(seconds=30)
# 32 random bytes: 256 bits, beyond guessing; URL-safe base64 for the cookie.
REFRESH_TOKEN_BYTES = 32
JWT_ALGORITHM = "HS256"

_hasher = PasswordHasher(
    time_cost=ARGON2_TIME_COST,
    memory_cost=ARGON2_MEMORY_KIB,
    parallelism=ARGON2_PARALLELISM,
)
_hash_slots = threading.BoundedSemaphore(MAX_CONCURRENT_HASHES)


def hash_password(password: str) -> str:
    """argon2id, as a PHC string ($argon2id$v=19$m=19456,t=2,p=1$…). Blocks: call it in a thread."""
    with _hash_slots:
        return _hasher.hash(password)


@cache
def _dummy_hash() -> str:
    return hash_password("no account has this password")  # pragma: allowlist secret


def verify_password(password_hash: str | None, password: str) -> bool:
    """True if the password matches. With no hash (unknown email) it verifies against a dummy
    hash anyway, so an unknown email takes as long as a wrong password. Blocks: call it in a
    thread."""
    stored = password_hash or _dummy_hash()  # outside the slot: it takes one of its own
    with _hash_slots:
        try:
            _hasher.verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False
    return password_hash is not None


@dataclass(frozen=True)
class Principal:
    """Who is calling, from a valid access token."""

    id: uuid.UUID
    role: Role


class InvalidToken(Exception):
    """Missing, malformed, badly signed or expired: a 401."""


def create_access_token(user_id: uuid.UUID, role: Role, secret: str, now: datetime) -> str:
    claims = {"sub": str(user_id), "role": role.value, "iat": now, "exp": now + ACCESS_TOKEN_TTL}
    return jwt.encode(claims, secret, algorithm=JWT_ALGORITHM)


def decode_access_token(token: str, secret: str) -> Principal:
    try:
        claims = jwt.decode(
            token,
            secret,
            algorithms=[JWT_ALGORITHM],  # never "none", never a key confusion
            options={"require": ["sub", "role", "iat", "exp"]},
        )
        return Principal(id=uuid.UUID(claims["sub"]), role=Role(claims["role"]))
    except (jwt.InvalidTokenError, ValueError) as error:
        raise InvalidToken(str(error)) from error


def new_refresh_token() -> str:
    return secrets.token_urlsafe(REFRESH_TOKEN_BYTES)


def refresh_token_hash(token: str) -> bytes:
    """What the database stores: a leaked table can't be replayed as cookies. A plain SHA-256 is
    enough, since the token is 256 random bits, not a password."""
    return hashlib.sha256(token.encode()).digest()


def utcnow() -> datetime:
    return datetime.now(UTC)
