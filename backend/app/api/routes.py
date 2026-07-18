"""REST endpoints: health, instrument catalog, AI coach."""

from fastapi import APIRouter, HTTPException

from app.models.schemas import CoachRequest, CoachResponse, Instrument
from app.services import transposition
from app.services.ai_service import ai_service
from app.services.music_theory import NOTE_NAMES

router = APIRouter()


@router.get("/health")
def health():
    return {"status": "ok", "ai": ai_service.provider}


@router.get("/api/instruments", response_model=list[Instrument])
def instruments():
    return transposition.list_instruments()


@router.post("/api/coach", response_model=CoachResponse)
def coach(request: CoachRequest):
    if not transposition.is_supported(request.instrument):
        raise HTTPException(404, f"unknown instrument: {request.instrument}")
    if request.concert_note not in NOTE_NAMES:
        raise HTTPException(
            422, f"concert_note must be one of {NOTE_NAMES} (sharps, not flats)"
        )
    return ai_service.explain(
        concert_note=request.concert_note,
        concert_octave=request.concert_octave,
        instrument=request.instrument,
        question=request.question,
        frequency=request.frequency,
    )
