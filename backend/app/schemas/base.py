"""What every request body shares (gameplan 9.5): no field it doesn't define, and no control
characters in any text.

Postgres refuses a NUL in text and in JSON, so one in a message or an email was a 500, and on a
chat channel a delivery that failed every retry. The other control characters are refused too:
nobody types them, and they can hide text in a log or on the dashboard.
"""

import re
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator

# The C0 controls and DEL, except tab, line feed and carriage return, which people do type.
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def has_control_characters(text: str) -> bool:
    return CONTROL_CHARACTERS.search(text) is not None


class InputModel(BaseModel):
    """The base of every request body: an unknown field, or a text field with a control character,
    is a 422."""

    model_config = ConfigDict(extra="forbid")

    @field_validator("*", mode="after")
    @classmethod
    def no_control_characters(cls, value: Any) -> Any:
        if isinstance(value, str) and has_control_characters(value):
            raise ValueError("must not contain control characters")
        return value
