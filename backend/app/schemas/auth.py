"""Auth request and response bodies (ADR 0027)."""

from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.models.user import Role
from app.schemas.base import InputModel

# RFC 5321's limit on an address's length.
MAX_EMAIL_CHARS = 320
# Far beyond any passphrase; stops a megabyte "password" being hashed.
MAX_PASSWORD_CHARS = 1024


class LoginRequest(InputModel):
    model_config = ConfigDict(extra="forbid")

    email: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_EMAIL_CHARS)
    ]
    password: Annotated[str, StringConstraints(min_length=1, max_length=MAX_PASSWORD_CHARS)]


class UserInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    email: str
    role: Role


class TokenResponse(BaseModel):
    """The access token goes in `Authorization: Bearer …`; keep it in memory only. The refresh
    token is in an HttpOnly cookie the page can't read."""

    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int = Field(..., description="Seconds until the access token expires")
    user: UserInfo
