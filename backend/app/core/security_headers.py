"""
Security headers on every API response (gameplan 7.4). A pure ASGI middleware, not Starlette's
BaseHTTPMiddleware (the decision log avoids it: it buffers and breaks streaming, the live stream
included). The 500 handler adds the same headers, because Starlette sends that response from
outside every middleware.
"""

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

# One year, in seconds: browsers then refuse plain HTTP to the API for that long after one visit.
# No includeSubDomains or preload: the API's host is the only one this app controls.
HSTS_MAX_AGE_SECONDS = 365 * 24 * 60 * 60

SECURITY_HEADERS = {
    # Never guess a content type: a JSON answer is never run as a script or shown as HTML.
    "X-Content-Type-Options": "nosniff",
    # Request URLs (which can hold ids) never leave in a Referer header.
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": f"max-age={HSTS_MAX_AGE_SECONDS}",
    # The API (and its /docs page) is never framed: no clickjacking.
    "X-Frame-Options": "DENY",
    # Only pages on the same site (the dashboard) may embed the API's responses.
    "Cross-Origin-Resource-Policy": "same-site",
}


class SecurityHeadersMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        async def send_with_headers(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                for name, value in SECURITY_HEADERS.items():
                    headers[name] = value
            await send(message)

        await self.app(scope, receive, send_with_headers)
