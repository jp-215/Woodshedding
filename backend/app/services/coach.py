"""RAG coach — retrieval-augmented streaming responses.

Flow (per the frontend contract): embed the prompt -> Moss top-k ->
emit `retrieval` first (so citation chips render before text) -> stream
the LLM -> emit `phrase` at sentence boundaries (for TTS) -> emit one
`suggestion` when a relevant lick exists -> `done`.

Providers reuse ai_service's resolution: openai | anthropic | stub. The
stub streams template text word-by-word so the whole SSE pipeline works
with zero API keys.
"""

import asyncio
import logging
import os
import re
from typing import AsyncIterator, List, Optional

from pydantic import BaseModel, Field

from app.db import load_seed
from app.services import transposition
from app.services.ai_service import SYSTEM_PROMPT, _resolve_provider
from app.services.moss_store import vector_store

logger = logging.getLogger(__name__)

_SENTENCE_END = re.compile(r"(.+?[.!?])(?:\s+|$)", re.S)


class CoachStreamRequest(BaseModel):
    context: str = Field(default="manuscript")  # manuscript | greats | video | chart
    note: Optional[dict] = None            # e.g. {"note": "A", "octave": 4, "written": ...}
    notes_window: Optional[list] = None    # recent NoteEvents from the frontend
    instrument: str = "alto_sax"
    bpm: Optional[float] = None
    key: Optional[str] = None
    reference_slug: Optional[str] = None   # e.g. "charlie-parker"
    user_id: Optional[str] = None
    question: Optional[str] = None         # optional free-text ask


def _retrieval_query(req: CoachStreamRequest) -> str:
    parts = []
    if req.question:
        parts.append(req.question)
    if req.reference_slug:
        parts.append(req.reference_slug.replace("-", " "))
    if req.note:
        parts.append(f"note {req.note.get('note', '')} on {req.instrument}")
    parts.append({"manuscript": "improvisation phrasing practice",
                  "greats": "jazz master biography technique",
                  "video": "jazz performance lesson",
                  "chart": "chord changes harmony"}.get(req.context, "jazz practice"))
    if req.key:
        parts.append(f"key of {req.key}")
    return " ".join(p for p in parts if p)


def _build_prompt(req: CoachStreamRequest, sources: List[dict]) -> str:
    lines = [f"Context screen: {req.context}. Instrument: {req.instrument}."]
    if transposition.is_supported(req.instrument):
        lines.append(
            f"This instrument transposes: written pitch is a "
            f"{transposition.interval_name(req.instrument)} above concert pitch."
        )
    if req.note:
        lines.append(f"Currently detected note: {req.note}.")
    if req.notes_window:
        lines.append(f"Recent notes played: {req.notes_window[-16:]}.")
    if req.bpm:
        lines.append(f"Tempo: {req.bpm:.0f} BPM.")
    if req.key:
        lines.append(f"Key: {req.key}.")
    if req.reference_slug:
        lines.append(f"The musician is studying {req.reference_slug.replace('-', ' ').title()}.")
    if sources:
        lines.append("\nRelevant reference material (cite naturally when useful):")
        for s in sources:
            lines.append(f"- {s['title']}: {s['snippet']}")
    if req.question:
        lines.append(f"\nThe musician asks: {req.question}")
    else:
        lines.append("\nGive one short, encouraging piece of coaching for this moment.")
    return "\n".join(lines)


def _find_suggestion(req: CoachStreamRequest, sources: List[dict]) -> Optional[dict]:
    licks = load_seed("licks_seed.json")["licks"]
    slugs = [req.reference_slug] if req.reference_slug else []
    slugs += [s["payload"].get("slug") for s in sources if s["payload"].get("slug")]
    for slug in slugs:
        for lick in licks:
            if lick["master_slug"] == slug:
                return {
                    "type": "suggestion",
                    "label": f"Try this: {lick['label']}",
                    "action": {
                        "kind": "midi",
                        "payload": {
                            "intervals": lick["intervals"],
                            "master_slug": lick["master_slug"],
                            "solo": lick["solo"],
                        },
                    },
                }
    return None


async def _stream_stub(prompt: str, req: CoachStreamRequest) -> AsyncIterator[str]:
    if req.note and transposition.is_supported(req.instrument):
        note = req.note.get("note", "A")
        octave = req.note.get("octave", 4)
        interval = transposition.interval_name(req.instrument)
        name = transposition.INSTRUMENTS[req.instrument]["name"]
        text = (
            f"You're sounding concert {note}{octave}. On {name} that's written a "
            f"{interval} up. Lock that conversion in with slow repetitions until "
            f"it's automatic. Keep your air steady and let the note ring. "
            f"When you're ready, try the same pitch in a ii-V-I so it lives "
            f"inside real harmony."
        )
    else:
        text = (
            "Nice work showing up to the shed. Pick one short phrase from a "
            "master you love and loop it until it sings. Small, focused reps "
            "beat an hour of noodling. Play it in three keys before you stop."
        )
    for word in text.split(" "):
        yield word + " "
        await asyncio.sleep(0.015)


async def _stream_openai(prompt: str) -> AsyncIterator[str]:
    import openai

    client = openai.AsyncOpenAI()
    stream = await client.chat.completions.create(
        model=os.getenv("OPENAI_MODEL", "gpt-5.1"),
        stream=True,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
    )
    async for chunk in stream:
        delta = chunk.choices[0].delta.content if chunk.choices else None
        if delta:
            yield delta


async def _stream_anthropic(prompt: str) -> AsyncIterator[str]:
    import anthropic

    client = anthropic.AsyncAnthropic()
    async with client.messages.stream(
        model="claude-opus-4-8",
        max_tokens=1024,
        thinking={"type": "adaptive"},
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    ) as stream:
        async for text in stream.text_stream:
            yield text


async def stream_coach(req: CoachStreamRequest) -> AsyncIterator[dict]:
    """Yield contract events: retrieval, delta, phrase, suggestion, done."""
    # 1. Retrieval first — citation chips render before any text arrives
    sources = []
    try:
        hits = await vector_store.search(["masters", "lessons"], _retrieval_query(req), k=4)
        sources = [
            {"title": h["title"], "url": h["payload"].get("url", ""), "snippet": h["snippet"]}
            for h in hits
        ]
    except Exception:
        logger.exception("retrieval failed; continuing without sources")
        hits = []
    yield {"type": "retrieval", "sources": sources}

    # 2. Stream the LLM (or stub), emitting deltas + sentence-boundary phrases
    prompt = _build_prompt(req, sources)
    provider = _resolve_provider()
    streams = {"openai": _stream_openai, "anthropic": _stream_anthropic}

    async def run(provider_name: str) -> AsyncIterator[str]:
        if provider_name in streams:
            return streams[provider_name](prompt)
        return _stream_stub(prompt, req)

    buffer = ""
    try:
        async for delta in await run(provider):
            buffer += delta
            yield {"type": "delta", "text": delta}
            while (match := _SENTENCE_END.match(buffer)) is not None:
                yield {"type": "phrase", "text": match.group(1).strip()}
                buffer = buffer[match.end():]
    except Exception:
        logger.exception("%s streaming failed; falling back to stub", provider)
        buffer = ""
        async for delta in _stream_stub(prompt, req):
            buffer += delta
            yield {"type": "delta", "text": delta}
            while (match := _SENTENCE_END.match(buffer)) is not None:
                yield {"type": "phrase", "text": match.group(1).strip()}
                buffer = buffer[match.end():]
    if buffer.strip():
        yield {"type": "phrase", "text": buffer.strip()}

    # 3. One actionable suggestion when we have a relevant lick
    suggestion = _find_suggestion(req, hits if sources else [])
    if suggestion:
        yield suggestion

    yield {"type": "done"}
