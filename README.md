# 🎷 Woodshedding

**Real-time AI-powered transposition for musicians.** Play into your mic —
Woodshedding detects the pitch live with the YIN algorithm and instantly shows
you the written note for your transposing instrument, plus an AI coach that
explains what's going on.

## The problem

Musicians spend hours mentally transposing their heroes — Coleman Hawkins,
Charlie Parker, Miles Davis — just to be semi-accurate. A recording sounds in
**concert pitch**, but an alto sax player reads in **Eb**: when the record
plays a concert A, the altoist has to finger an F#. Doing that conversion in
your head, note after note, is the slowest part of transcribing a solo.

Woodshedding does it autonomously, in close to real time:

```
🎤 microphone
   → FastAPI WebSocket
   → Audio Service    (buffering, windowing, normalization)
   → DSP Service      (noise gate, band-pass filter, YIN pitch detection)
   → Music Theory     (frequency → MIDI → note → octave → cents)
   → Transposition    (concert pitch → written pitch, e.g. concert A → alto sax F#)
   → AI Coach         (explains the transposition, practice tips)
   → JSON → ⚛️ React frontend
```

## Repository layout

| Path | What it is |
|---|---|
| [`backend/`](backend/) | FastAPI backend — WebSocket pitch pipeline, YIN (from-scratch numpy), transposition engine, AI coach. See [`backend/README.md`](backend/README.md) for setup, API docs, and the WebSocket protocol. |
| [`FRONTEND_AGENT.md`](FRONTEND_AGENT.md) | **Hand this to the Lovable agent** — complete frontend build brief: every endpoint, WS/SSE event, code snippets, and UI requirements. |
| [`backend/FRONTEND.md`](backend/FRONTEND.md) | Backend-side contract reference (protocol details + implementation deltas). |

## Tech highlights

- **YIN pitch detection** implemented from scratch in numpy — difference
  function via FFT autocorrelation, CMNDF, absolute threshold, and parabolic
  interpolation for sub-Hz precision. The most accurate fundamental-frequency
  estimator for monophonic signals.
- **~43 ms analysis windows** (2048 samples @ 48 kHz) with 50% overlap, behind
  a stateful Butterworth band-pass and an RMS noise gate.
- **Interval-correct transposition** for Eb instruments (alto sax, bari sax,
  alto clarinet) and concert-pitch instruments (flute, violin, piano) — adding
  a new instrument is one table row.
- **Provider-agnostic AI coach** — Anthropic Claude, OpenAI, or an offline
  stub, switched with a single `AI_PROVIDER` env var.
- **Deploys on Railway from the Dockerfile** — set the service root directory
  to `backend/` and it just works (healthcheck, `$PORT` binding, WebSockets).

## Quick start

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Then open `ws://localhost:8000/ws/pitch` from the frontend, or run the tests:

```bash
.venv/bin/python -m pytest tests/   # 44 tests: YIN accuracy, theory, transposition, providers
```

---

*Woodshedding (n.) — jazz slang for practicing in isolation until you've*
*mastered your instrument. Go shed.* 🪵
