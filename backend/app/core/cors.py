"""
CORS for the dashboard's origin only (gameplan 7.4). Starlette's CORSMiddleware adds
Access-Control-Allow-Credentials (and its other fixed headers) to every response that carries an
Origin, allowed or not. Without Access-Control-Allow-Origin a browser still refuses the response,
but a refused origin should see no CORS headers at all, so this answers it without them.
"""

from starlette.datastructures import Headers
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import PlainTextResponse, Response
from starlette.types import Message, Send


class OriginOnlyCORSMiddleware(CORSMiddleware):
    def _refused(self, request_headers: Headers) -> bool:
        origin = request_headers.get("origin")
        return origin is not None and not self.is_allowed_origin(origin=origin)

    async def send(self, message: Message, send: Send, request_headers: Headers) -> None:
        if self._refused(request_headers):
            await send(message)  # untouched: no CORS headers
        else:
            await super().send(message, send, request_headers)

    def preflight_response(self, request_headers: Headers) -> Response:
        if not self._refused(request_headers):
            return super().preflight_response(request_headers)
        return PlainTextResponse("Disallowed CORS origin", status_code=400)
