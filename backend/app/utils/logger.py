"""
Structured logging: one JSON object per line, on stdout only (no log files; the platform collects
stdout). Audit events carry their fields in `extra={"fields": {...}}`.
"""

import json
import logging
import re
import sys
from datetime import UTC, datetime

logger = logging.getLogger("samarthansathi")

# Uvicorn sets up its own handlers before importing the app; these are routed through ours instead.
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error", "uvicorn.access")


class JsonFormatter(logging.Formatter):
    """Time, level, logger name and message, plus any `fields` and the traceback, as JSON."""

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info:
            entry["traceback"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str)


SILENCED_LOGGERS = ("httpx", "httpcore")

# Meta's webhook verification sends the verify token in the query string (ADR 0034), and uvicorn's
# access log records each request's path with its query. Its value is blanked before the line is
# written.
SECRET_QUERY = re.compile(r"(hub\.verify_token=)[^&\s\"]*")
REDACTED = "<redacted>"


class RedactSecrets(logging.Filter):
    """Blank the secrets a URL can carry in a log record's arguments (uvicorn's access log)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.args, tuple):
            record.args = tuple(
                SECRET_QUERY.sub(rf"\g<1>{REDACTED}", a) if isinstance(a, str) else a
                for a in record.args
            )
        if isinstance(record.msg, str):
            record.msg = SECRET_QUERY.sub(rf"\g<1>{REDACTED}", record.msg)
        return True


def configure_logging(level: int = logging.INFO) -> None:
    """Send every log record (the app's and uvicorn's) to stdout as JSON. Safe to call twice."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)
    for name in UVICORN_LOGGERS:
        logging.getLogger(name).handlers = []
        logging.getLogger(name).propagate = True
    access = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, RedactSecrets) for f in access.filters):
        access.addFilter(RedactSecrets())
    # httpx logs every request's URL at INFO, and a Telegram Bot API URL carries the bot's token
    # (ADR 0033). Only warnings and errors, which name no URL.
    for name in SILENCED_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def log_request_processing(
    request_id: str, channel: str, need_type: str | None, urgency_level: str, message_length: int
) -> None:
    """Audit event for a stored request. Never the message text: it can contain phone numbers."""
    logger.info(
        "request_processed",
        extra={
            "fields": {
                "event": "request_processed",
                "request_id": str(request_id),
                "channel": channel,
                "need_type": need_type,
                "urgency_level": urgency_level,
                "message_length": message_length,
            }
        },
    )


def log_dispatch(
    request_id: str, resource_id: str, quantity: int, distance_km: float | None = None
) -> None:
    """Audit event for a successful dispatch."""
    logger.info(
        "resource_dispatched",
        extra={
            "fields": {
                "event": "resource_dispatched",
                "request_id": str(request_id),
                "resource_id": str(resource_id),
                "quantity": quantity,
                "distance_km": distance_km,
            }
        },
    )
