"""Real-time pitch pipeline: /ws/pitch

Protocol (documented for the frontend in README.md):

  1. Client connects and sends a JSON config message:
       {"type": "config", "sample_rate": 48000, "instrument": "alto_sax"}
  2. Client streams BINARY Float32 PCM chunks (little-endian, mono).
     Any chunk size — the ring buffer reassembles analysis windows.
  3. Server pushes JSON events:
       {"type": "note", frequency, confidence, cents, concert, written, instrument}
       {"type": "silence"}                        (voiced -> silence transition)
       {"type": "error", "message": ...}
  4. Client may switch instruments mid-stream:
       {"type": "set_instrument", "instrument": "bari_sax"}

Pipeline per binary chunk:
  decode -> band-pass filter (stateful) -> ring buffer -> per window:
  noise gate -> normalize -> YIN -> music theory -> transposition -> emit
"""

import json
import time

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.config import settings
from app.models.schemas import ConfigMessage
from app.services import transposition
from app.services.analysis import Analyzer
from app.services.audio_service import AudioService
from app.services.dsp_service import DSPService
from app.services.music_theory import analyze_frequency

router = APIRouter()


class PitchSession:
    """State for one WebSocket connection."""

    def __init__(self, sample_rate: int, instrument: str):
        self.sample_rate = sample_rate
        self.instrument = instrument
        self.audio = AudioService()
        self.dsp = DSPService(sample_rate)
        self.analyzer = Analyzer()
        self.last_midi = None
        self.last_emit = 0.0
        self.was_voiced = False

    def process(self, data: bytes):
        """Run one binary chunk through the pipeline; yield event dicts."""
        samples = self.audio.decode(data)
        if len(samples) == 0:
            return
        filtered = self.dsp.filter_chunk(samples)
        for window in self.audio.feed(filtered):
            result = self.dsp.detect(window)
            now = time.monotonic()
            if result is None:
                if self.was_voiced:
                    self.was_voiced = False
                    self.last_midi = None
                    # Analyzer emits {"type": "silence", duration_ms} plus a
                    # phrase_boundary when the pause ends a real phrase.
                    yield from self.analyzer.on_silence(now)
                continue
            frequency, confidence = result
            if confidence < settings.min_confidence:
                continue
            self.was_voiced = True
            analysis = analyze_frequency(frequency)
            midi = analysis["midi"]
            # Feed every accepted window to the analyzer — it debounces onsets
            # internally and may emit tempo_lock / chord_guess / similarity_ping
            yield from self.analyzer.on_window(midi, now)
            # Debounce: emit when the note changes, or at most every
            # emit_interval_ms for cents/frequency updates on a held note.
            note_changed = midi != self.last_midi
            interval_ok = (now - self.last_emit) * 1000 >= settings.emit_interval_ms
            if not note_changed and not interval_ok:
                continue
            self.last_midi = midi
            self.last_emit = now
            written = transposition.transpose(midi, self.instrument)
            yield {
                "type": "note",
                "frequency": round(frequency, 2),
                "confidence": round(confidence, 3),
                "cents": analysis["cents"],
                "concert": {
                    "note": analysis["note"],
                    "octave": analysis["octave"],
                    "midi": midi,
                },
                "written": written,
                "instrument": self.instrument,
            }


@router.websocket("/ws/pitch")
async def pitch_websocket(websocket: WebSocket):
    await websocket.accept()
    session = None
    try:
        while True:
            message = await websocket.receive()
            if message["type"] == "websocket.disconnect":
                break

            text = message.get("text")
            if text is not None:
                try:
                    payload = json.loads(text)
                except json.JSONDecodeError:
                    await websocket.send_json(
                        {"type": "error", "message": "invalid JSON"}
                    )
                    continue

                msg_type = payload.get("type")
                if msg_type == "config":
                    try:
                        config = ConfigMessage(**payload)
                    except Exception as exc:
                        await websocket.send_json(
                            {"type": "error", "message": f"bad config: {exc}"}
                        )
                        continue
                    if not transposition.is_supported(config.instrument):
                        await websocket.send_json(
                            {
                                "type": "error",
                                "message": f"unknown instrument: {config.instrument}",
                            }
                        )
                        continue
                    session = PitchSession(config.sample_rate, config.instrument)
                    await websocket.send_json(
                        {
                            "type": "ready",
                            "sample_rate": config.sample_rate,
                            "instrument": config.instrument,
                        }
                    )
                elif msg_type == "set_instrument":
                    instrument = payload.get("instrument", "")
                    if session is None or not transposition.is_supported(instrument):
                        await websocket.send_json(
                            {
                                "type": "error",
                                "message": f"unknown instrument: {instrument}",
                            }
                        )
                        continue
                    session.instrument = instrument
                    await websocket.send_json(
                        {"type": "ready", "instrument": instrument}
                    )
                else:
                    await websocket.send_json(
                        {"type": "error", "message": f"unknown message type: {msg_type}"}
                    )
                continue

            data = message.get("bytes")
            if data:
                if session is None:
                    await websocket.send_json(
                        {"type": "error", "message": "send a config message first"}
                    )
                    continue
                for event in session.process(data):
                    await websocket.send_json(event)
    except WebSocketDisconnect:
        pass
