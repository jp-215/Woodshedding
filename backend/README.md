# Woodshedding Backend

Real-time pitch detection and transposition for musicians. Listens to a live
performance through the browser microphone, detects the fundamental frequency
with the **YIN algorithm**, and translates concert pitch into the written pitch
of a transposing instrument (default: **alto saxophone, Eb** — concert A →
written F#). An AI coach (Claude) explains transpositions on demand.

**Pipeline:**
Microphone → WebSocket → Audio Service (buffer/window/normalize) → DSP Service
(noise gate, band-pass, YIN) → Music Theory (freq → MIDI → note/octave/cents)
→ Transposition (concert → written) → JSON → React frontend.

## Run

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Tests: `.venv/bin/python -m pytest tests/`

### AI coach provider

The coach is provider-agnostic, selected by `AI_PROVIDER` (see `.env.example`):

| `AI_PROVIDER` | Behavior |
|---|---|
| `auto` (default) | Anthropic if `ANTHROPIC_API_KEY` set, else OpenAI if `OPENAI_API_KEY` set, else stub |
| `anthropic` | Claude (`claude-opus-4-8`) |
| `openai` | OpenAI (`OPENAI_MODEL`, default `gpt-5.1`) |
| `stub` | Built-in offline explainer — no key needed |

All providers return the same `{text, source}` shape; provider failures fall
back to the stub, so the frontend never breaks. `/health` reports the active
provider.

## Docker

```bash
docker build -t woodshedding-backend .
docker run -e PORT=8080 -p 8080:8080 woodshedding-backend
```

The container binds `0.0.0.0:$PORT` (defaults to 8000), exactly what Railway
expects.

## Deploy to Railway

1. Push this project to its own GitHub repo (Railway deploys from GitHub).
2. Railway → New Project → Deploy from GitHub repo.
3. In the service settings, set **Root Directory** to `backend` — Railway then
   finds the `Dockerfile` and `railway.json` (healthcheck on `/health` is
   preconfigured).
4. Add environment variables as needed: `AI_PROVIDER`, `ANTHROPIC_API_KEY`
   or `OPENAI_API_KEY` (all optional — the stub coach works with none).
5. Generate a public domain. The frontend connects to
   `wss://<service>.up.railway.app/ws/pitch` (wss, not ws — Lovable serves
   over https and browsers block mixed content). WebSockets work on Railway
   out of the box; no extra config.

Frontend build spec: see `FRONTEND.md`.

## REST API

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | `{"status", "ai": provider, "moss": "cloud" \| "local"}` |
| `/api/instruments` | GET | Instrument catalog for the UI picker |
| `/api/search` | POST | Moss semantic search over `masters` / `lessons` / `transcripts` |
| `/api/coach` | POST | **SSE** RAG coach: `retrieval → delta → phrase → suggestion → done` |
| `/api/greats` (+`/:slug`, `/:slug/related`, `/:slug/media`) | GET | Master profiles (21 seeded), vector-similar artists, media |
| `/api/videos` (+`/:id`, `/trending`, `/refresh`) | GET/POST | Curated video feed with filters + cursor; Bright Data refresh |
| `/api/scrape/enqueue`, `/api/scrape/jobs` | POST/GET | Bright Data job control |
| `/api/public/brightdata/webhook` | POST | HMAC-signed ingestion callback (DB + Moss) |

Full request/response shapes, SSE framing, and contract deltas: `FRONTEND.md`.

## WebSocket protocol — `ws://localhost:8000/ws/pitch`

### 1. Handshake (JSON, text frame)

```json
{"type": "config", "sample_rate": 48000, "instrument": "alto_sax"}
```

Use the `AudioContext.sampleRate` you actually got from the browser — don't
hardcode 48000. Server replies `{"type": "ready", ...}`.

### 2. Stream audio (binary frames)

Send raw **Float32 PCM, mono, little-endian** — exactly what an AudioWorklet
gives you. Any chunk size works; batching ~1024 samples per message is a good
tradeoff.

```js
// In an AudioWorkletProcessor: accumulate 128-sample quanta, post to main
// thread, then:
ws.send(float32Array.buffer);
```

### 3. Receive events (JSON, text frames)

```json
{
  "type": "note",
  "frequency": 440.01,
  "confidence": 0.998,
  "cents": 0,
  "concert": {"note": "A", "octave": 4, "midi": 69},
  "written": {"note": "F#", "octave": 5, "midi": 78},
  "instrument": "alto_sax"
}
```

- `confidence` — 0..1; already filtered server-side (≥ 0.5), but you can grey
  out readings below ~0.8.
- `cents` — −50..+50 deviation from the tempered pitch (drive a tuner needle).
- `{"type": "silence"}` — sent once when the player stops; clear the display.
- `{"type": "error", "message": "..."}` — protocol errors.

Events are debounced: a new event fires when the note changes, and at most
every 100 ms while a note is held (for the cents/tuner display).

### 4. Switch instrument mid-stream (JSON, text frame)

```json
{"type": "set_instrument", "instrument": "bari_sax"}
```

## Instruments

| id | Key | Written vs concert |
|---|---|---|
| `alto_sax` (default) | Eb | major 6th up (concert A4 → written F#5) |
| `bari_sax` | Eb | octave + major 6th up |
| `alto_clarinet` | Eb | major 6th up |
| `flute`, `violin`, `piano` | C | identical (concert pitch) |

Adding a new instrument = one row in `app/services/transposition.py`
(`tenor_sax` would be `+14`, `trumpet`/Bb clarinet `+2`, French horn `+7`).

## Architecture notes

- **YIN** is implemented from scratch in numpy (`app/services/dsp_service.py`):
  difference function via FFT autocorrelation (O(n log n)), CMNDF, absolute
  threshold 0.15, parabolic interpolation for sub-Hz precision.
- Analysis windows are 2048 samples with 50% overlap (~43 ms at 48 kHz).
- A stateful 4th-order Butterworth band-pass (60–2500 Hz) and an RMS noise
  gate run ahead of YIN.
- The AI coach is REST-only (never in the per-frame path), so pitch latency
  is independent of the Claude API.
