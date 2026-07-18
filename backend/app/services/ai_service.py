"""AI coach service — provider-agnostic.

Explains transpositions and gives practice tips. The provider is chosen
by the AI_PROVIDER env var:

    anthropic  -> Claude (claude-opus-4-8) via the Anthropic SDK
    openai     -> OpenAI via the official openai SDK (model: OPENAI_MODEL)
    stub       -> deterministic offline explainer (no key required)
    auto       -> (default) anthropic if ANTHROPIC_API_KEY is set,
                  else openai if OPENAI_API_KEY is set, else stub

All providers return the same {text, source} shape, and any provider
failure falls back to the stub, so the frontend never breaks. Called on
demand from REST (POST /api/coach), never per audio frame, so the
real-time pitch path carries no network latency.
"""

import logging
import os

from dotenv import load_dotenv

from app.services import transposition
from app.services.music_theory import NOTE_NAMES, note_label

logger = logging.getLogger(__name__)

# Pick up keys/config from backend/.env before AIService is instantiated.
load_dotenv()

SYSTEM_PROMPT = """You are a friendly, expert music coach inside a real-time \
transposition app for jazz musicians. The user plays a transposing instrument \
and is transcribing/playing along with recordings (Coleman Hawkins, Charlie \
Parker, Miles Davis...). You receive the detected concert pitch and its \
written equivalent for their instrument.

Keep answers short (2-4 sentences), conversational, and playable — they may be \
read aloud by text-to-speech. Explain the interval relationship when helpful, \
and offer one concrete practice tip when it fits. No markdown, no lists."""


def _resolve_provider() -> str:
    requested = os.getenv("AI_PROVIDER", "auto").lower()
    if requested in ("anthropic", "openai", "stub"):
        if requested == "anthropic" and not os.getenv("ANTHROPIC_API_KEY"):
            logger.warning("AI_PROVIDER=anthropic but ANTHROPIC_API_KEY unset; using stub")
            return "stub"
        if requested == "openai" and not os.getenv("OPENAI_API_KEY"):
            logger.warning("AI_PROVIDER=openai but OPENAI_API_KEY unset; using stub")
            return "stub"
        return requested
    # auto
    if os.getenv("ANTHROPIC_API_KEY"):
        return "anthropic"
    if os.getenv("OPENAI_API_KEY"):
        return "openai"
    return "stub"


class AIService:
    def __init__(self):
        self.provider = _resolve_provider()
        self._client = None
        if self.provider == "anthropic":
            import anthropic

            self._client = anthropic.Anthropic()
        elif self.provider == "openai":
            import openai

            self._client = openai.OpenAI()

    def explain(
        self,
        concert_note: str,
        concert_octave: int,
        instrument: str,
        question: str = None,
        frequency: float = None,
    ) -> dict:
        info = transposition.INSTRUMENTS[instrument]
        # Reconstruct MIDI from name+octave to compute the written note.
        concert_midi = NOTE_NAMES.index(concert_note) + (concert_octave + 1) * 12
        written = transposition.transpose(concert_midi, instrument)
        context = {
            "concert": f"{concert_note}{concert_octave}",
            "written": note_label(written["midi"]),
            "instrument": info["name"],
            "key": info["key"],
            "interval": transposition.interval_name(instrument),
            "frequency": frequency,
        }

        if self.provider == "anthropic":
            try:
                return {"text": self._ask_claude(context, question), "source": "claude"}
            except Exception:
                logger.exception("Claude request failed; falling back to stub")
        elif self.provider == "openai":
            try:
                return {"text": self._ask_openai(context, question), "source": "openai"}
            except Exception:
                logger.exception("OpenAI request failed; falling back to stub")
        return {"text": self._stub(context, question), "source": "stub"}

    @staticmethod
    def _user_message(context: dict, question: str = None) -> str:
        freq = f" ({context['frequency']:.1f} Hz)" if context.get("frequency") else ""
        msg = (
            f"Detected concert pitch: {context['concert']}{freq}. "
            f"Instrument: {context['instrument']} (in {context['key']}). "
            f"Written pitch for this instrument: {context['written']} "
            f"(a {context['interval']} above concert)."
        )
        if question:
            msg += f"\n\nThe musician asks: {question}"
        else:
            msg += "\n\nBriefly explain this transposition to the musician."
        return msg

    def _ask_claude(self, context: dict, question: str = None) -> str:
        response = self._client.messages.create(
            model="claude-opus-4-8",
            max_tokens=1024,
            thinking={"type": "adaptive"},
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": self._user_message(context, question)}],
        )
        return next(b.text for b in response.content if b.type == "text")

    def _ask_openai(self, context: dict, question: str = None) -> str:
        response = self._client.chat.completions.create(
            model=os.getenv("OPENAI_MODEL", "gpt-5.1"),
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": self._user_message(context, question)},
            ],
        )
        return response.choices[0].message.content

    @staticmethod
    def _stub(context: dict, question: str = None) -> str:
        if context["interval"].startswith("unison"):
            text = (
                f"The {context['instrument']} is a concert-pitch instrument, so "
                f"what you hear is what you play: {context['concert']} is written "
                f"{context['written']}. Nothing to transpose — just match the pitch."
            )
        else:
            text = (
                f"Concert {context['concert']} is written {context['written']} on "
                f"{context['instrument']} — the written note sits a "
                f"{context['interval']} above the sounding pitch, because the "
                f"{context['instrument']} is in {context['key']}. Practice tip: "
                f"drill this interval until the conversion is automatic."
            )
        if question:
            text += (
                " (AI coach is running in offline mode — set an API key to get "
                "answers to specific questions.)"
            )
        return text


ai_service = AIService()
