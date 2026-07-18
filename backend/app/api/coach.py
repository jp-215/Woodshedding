"""D. Coach — POST /api/coach as Server-Sent Events (text/event-stream).

Event order per the contract: retrieval -> delta* -> phrase* ->
suggestion? -> done.
"""

import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.services.coach import CoachStreamRequest, stream_coach

router = APIRouter()


@router.post("/api/coach")
async def coach_sse(request: CoachStreamRequest):
    async def event_source():
        async for event in stream_coach(request):
            yield f"data: {json.dumps(event)}\n\n"

    return StreamingResponse(
        event_source(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
