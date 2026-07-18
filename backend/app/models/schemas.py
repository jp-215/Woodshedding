"""Pydantic models for the WebSocket protocol and REST API."""

from typing import Optional

from pydantic import BaseModel, Field


class Note(BaseModel):
    """A single pitch expressed as note name + octave + MIDI number."""

    note: str
    octave: int
    midi: int


class NoteEvent(BaseModel):
    """Pushed to the client for every accepted detection."""

    type: str = "note"
    frequency: float
    confidence: float
    cents: int
    concert: Note
    written: Note
    instrument: str


class SilenceEvent(BaseModel):
    """Pushed once when the signal transitions from voiced to silence."""

    type: str = "silence"


class ErrorEvent(BaseModel):
    type: str = "error"
    message: str


class ConfigMessage(BaseModel):
    """First message the client sends after connecting to /ws/pitch."""

    type: str = "config"
    sample_rate: int = Field(gt=8000, lt=200000)
    instrument: str = "alto_sax"


class Instrument(BaseModel):
    id: str
    name: str
    key: str
    offset: int
    description: str


class CoachRequest(BaseModel):
    """POST /api/coach — ask the AI coach about a detected note."""

    frequency: Optional[float] = None
    concert_note: str
    concert_octave: int
    instrument: str = "alto_sax"
    question: Optional[str] = None


class CoachResponse(BaseModel):
    text: str
    source: str  # "claude" or "stub"
