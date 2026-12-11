"""GET /stream: the dashboard's live updates over Server-Sent Events (gameplan 7.3, ADR 0028)."""

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from app.api.policies import require_dispatcher
from app.services.auth import Principal, utcnow
from app.services.live import TooManyStreams, broker, event_stream

router = APIRouter(tags=["Live updates"])

# No caching, and no buffering in a proxy (nginx honours X-Accel-Buffering), so each event
# reaches the browser when it is sent.
STREAM_HEADERS = {"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}


@router.get(
    "/stream",
    summary="Live updates for the dashboard (Server-Sent Events)",
    description='text/event-stream. Each event is `data: {"kind": …, "id": …}` with kind '
    "request_created, request_changed or resource_changed: refetch what it names. A comment line "
    "every 25 s keeps the connection open. The stream ends when the access token expires: "
    "refresh and reconnect. 503 when too many streams are open. The token goes in the "
    "Authorization header, never the URL.",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}}, 503: {"description": "Too many"}},
)
async def stream(principal: Principal = Depends(require_dispatcher)) -> StreamingResponse:
    try:
        queue = broker.subscribe()
    except TooManyStreams as error:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Too many live connections right now: refresh the page in a minute",
        ) from error
    return StreamingResponse(
        event_stream(queue, principal.expires_at, utcnow),
        media_type="text/event-stream",
        headers=STREAM_HEADERS,
    )
