"""A cap on every request body (gameplan 9.5), so no POST can make the API hold megabytes in
memory on Render Free's 512 MB. A pure ASGI middleware, like security_headers.py: it counts the
body as it arrives, so a body without a Content-Length is capped too.
"""

from fastapi import HTTPException, status
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.services.whatsapp import WEBHOOK_PATH as WHATSAPP_WEBHOOK_PATH

# Every route but one: the largest body the dashboard sends is a 5000-character message, each
# character up to 12 bytes as escaped JSON (a surrogate pair), with its corrections: about 63 KB.
MAX_BODY_BYTES = 128 * 1024
# Meta's webhook: its documented maximum payload is 3 MB, and it batches several messages in one.
WHATSAPP_MAX_BODY_BYTES = 3 * 1024 * 1024


def body_limit(path: str, api_prefix: str) -> int:
    return WHATSAPP_MAX_BODY_BYTES if path == api_prefix + WHATSAPP_WEBHOOK_PATH else MAX_BODY_BYTES


def too_large(limit: int) -> str:
    return f"Request body too large: this route takes at most {limit} bytes"


class BodyLimitMiddleware:
    def __init__(self, app: ASGIApp, api_prefix: str) -> None:
        self.app = app
        self.api_prefix = api_prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = body_limit(scope["path"], self.api_prefix)
        declared = Headers(scope=scope).get("content-length")
        if declared is not None and (not declared.isdigit() or int(declared) > limit):
            response = JSONResponse(
                {"detail": too_large(limit)}, status_code=status.HTTP_413_CONTENT_TOO_LARGE
            )
            await response(scope, receive, send)
            return

        received = 0

        async def counted() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > limit:
                    # An HTTPException: FastAPI's body parsing re-raises these as they are (any
                    # other error there becomes a 400), and the route's handler answers 413.
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE, detail=too_large(limit)
                    )
            return message

        await self.app(scope, counted, send)
