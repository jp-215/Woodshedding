"""REST endpoints: health and instrument catalog.

(The AI coach moved to the SSE endpoint in app/api/coach.py.)
"""

from fastapi import APIRouter

from app.models.schemas import Instrument
from app.services import transposition
from app.services.ai_service import ai_service
from app.services.moss_store import vector_store

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok", "ai": ai_service.provider, "moss": vector_store.name}


@router.get("/api/instruments", response_model=list[Instrument])
def instruments():
    return transposition.list_instruments()
