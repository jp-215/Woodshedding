# Woodshedding Frontend — Requirements Spec

Build a React + TypeScript single-page app (Lovable) that connects to the
Woodshedding backend for real-time pitch detection and transposition. This
document is the complete contract with the backend — everything the frontend
needs is here.

## Configuration

One constant/env value: the backend base URL.

- Local dev: `http://localhost:8000` → WebSocket `ws://localhost:8000/ws/pitch`
- Production (Railway): `https://<service>.up.railway.app` → WebSocket
  `wss://<service>.up.railway.app/ws/pitch`

Always derive the WS URL from the base URL (`https` → `wss`, `http` → `ws`).
Browsers block `ws://` from an `https` page (mixed content), so production
**must** use `wss://`.

## 1. Audio capture (the microphone path)

1. `navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false } })`
   — disable browser processing; it distorts pitch detection for instruments.
2. Create an `AudioContext` (do **not** force a sampleRate — use whatever the
   device gives you, usually 48000).
3. Use an **AudioWorklet** (not the deprecated ScriptProcessorNode). The
   worklet receives 128-sample Float32 quanta; accumulate 8 quanta (1024
   samples) and `port.postMessage` the Float32Array (transfer the buffer).
4. On the main thread, forward each buffer to the WebSocket:
   `ws.send(float32Array.buffer)` — **binary frame, raw Float32 PCM, mono**.

## 2. WebSocket protocol — `/ws/pitch`

**Handshake:** after `onopen`, send one JSON text message:

```json
{"type": "config", "sample_rate": 48000, "instrument": "alto_sax"}
```

`sample_rate` must be the real `audioContext.sampleRate`. Wait for
`{"type": "ready", ...}` before streaming audio.

**Then:** stream binary audio buffers (section 1).

**Server → client events (JSON text frames):**

```jsonc
// A detected note (the main event)
{
  "type": "note",
  "frequency": 440.01,       // Hz
  "confidence": 0.998,       // 0..1, already filtered >= 0.5 server-side
  "cents": -3,               // -50..+50 deviation from tempered pitch
  "concert": {"note": "A",  "octave": 4, "midi": 69},
  "written": {"note": "F#", "octave": 5, "midi": 78},
  "instrument": "alto_sax"
}

{"type": "silence"}                       // player stopped — clear the display
{"type": "ready", "instrument": "..."}    // config / instrument-switch ack
{"type": "error", "message": "..."}       // protocol error — show a toast
```

Note events arrive when the note changes, and at most every 100 ms while a
note is held (use those for the tuner needle).

**Switch instrument mid-stream** (JSON text frame):

```json
{"type": "set_instrument", "instrument": "bari_sax"}
```

**Reconnect:** on `onclose`/`onerror`, retry with backoff (e.g. 1s → 2s → 4s,
max ~10s) and re-send the config message after reconnecting.

## 3. REST API

| Endpoint | Method | Purpose |
|---|---|---|
| `GET /health` | GET | `{"status":"ok","ai":"anthropic"\|"openai"\|"stub"}` |
| `GET /api/instruments` | GET | Array of `{id, name, key, offset, description}` — build the instrument picker from this, don't hardcode |
| `POST /api/coach` | POST | AI coach (see below) |

**Coach request:**

```json
{
  "concert_note": "A",
  "concert_octave": 4,
  "instrument": "alto_sax",
  "frequency": 440.0,
  "question": "optional free-text question"
}
```

Note names use **sharps only** (`C, C#, D, ... A#, B`) — pass the `concert.note`
from the last note event verbatim. Response: `{"text": "...", "source": "..."}`.

## 4. UI requirements

- **Hero display:** the *written* note for the selected instrument, huge
  (this is the answer the musician wants). Concert note + frequency smaller
  beneath it.
- **Tuner:** needle or bar driven by `cents` (−50..+50, green near 0).
- **Confidence:** dim/grey the display when `confidence < 0.8`.
- **Silence:** fade the display on `{"type": "silence"}`.
- **Instrument picker:** populated from `/api/instruments`; default
  `alto_sax`; switching sends `set_instrument` (no reconnect needed).
- **Coach panel:** "Explain this note" button (sends the last note event to
  `/api/coach`) + optional question input. Render the returned `text` AND
  speak it with `speechSynthesis.speak(new SpeechSynthesisUtterance(text))`
  — this is the voice-agent part; TTS is entirely in the browser.
- **States:** mic-permission prompt/denied, connecting, connected/live,
  disconnected (retrying), backend error.
- **Note history (nice-to-have):** scrolling list of recent notes — the raw
  material for transcribing solos.

## 5. "Spice It Up" contract — implementation status

The backend implements ship-order phases 1–5 of the contract. Honest deltas
from the original spec are marked ⚠️.

### Implemented surface

| Contract section | Status |
|---|---|
| C. `POST /api/search` | ✅ Moss-powered (`{query, collections?, k?}` → `{results}`) |
| D. `POST /api/coach` SSE | ✅ `retrieval → delta* → phrase* → suggestion? → done` |
| A. `/api/greats`, `/:slug`, `/:slug/related`, `/:slug/media` | ✅ 21 seeded masters |
| B. `/api/videos`, `/:id`, `/refresh`, `/trending` | ✅ seeded; Bright Data fills when key lands |
| G. `/api/scrape/enqueue`, `/api/scrape/jobs`, webhook | ✅ minimal job tracking + HMAC webhook |
| WS `phrase_boundary`, `chord_guess`, `tempo_lock`, `silence+duration`, `similarity_ping` | ✅ live |
| E. `/api/transcribe` extension | ⏳ deferred |
| F. `/api/me/solos` (+compare) | ⏳ deferred (Moss `transcripts` collection already provisioned) |

### ⚠️ Contract deltas

- **Moss env vars:** the real Moss SDK authenticates with `MOSS_PROJECT_ID` +
  `MOSS_PROJECT_KEY` (not `MOSS_URL`/`MOSS_API_KEY`). Moss does its own
  embedding (`moss-minilm`) — no embedding-model column needed.
- **Bright Data env var:** the key is `BRIGHT_DATA` on Railway
  (`BRIGHTDATA_API_KEY` accepted as alias); zone env `BRIGHTDATA_ZONE`
  defaults to `music`.
- **Cursor semantics:** `next_cursor` is an opaque integer offset; pass it
  back verbatim; `null` = end of feed.
- **`silence` event** now carries `duration_ms` (gap since the last note
  onset when the pipeline flipped to silence).
- **SSE framing:** every event is one `data: {json}\n\n` frame; no `event:`
  field, no heartbeats. `suggestion.action` is
  `{kind: "midi", payload: {intervals, master_slug, solo}}` — semitone
  intervals, transposition-invariant.
- **Hero images / video URLs are curated placeholders** (placehold.co images,
  YouTube search URLs) until Bright Data enrichment replaces them — the
  shapes match the contract so the UI needs no changes when real data lands.
- **`/api/coach` replaced** the earlier JSON version (same path, now SSE).

### New WS events (in addition to `note` / `ready` / `error`)

```jsonc
{"type": "silence", "duration_ms": 480}
{"type": "phrase_boundary", "at": 1234.567, "notes_count": 7}   // at = server monotonic seconds
{"type": "tempo_lock", "bpm": 121.5, "confidence": 0.84}         // re-emitted when BPM shifts ≥3
{"type": "chord_guess", "symbol": "Dm7", "confidence": 0.81}     // emitted on change
{"type": "similarity_ping", "master_slug": "john-coltrane",
 "solo": "Acknowledgement (A Love Supreme)", "score": 1.0}       // ≥10 s cooldown between pings
```

`similarity_ping` is matched on interval contours from the seeded lick
library (`app/data/licks_seed.json`) — playing the four-note A Love Supreme
motif (F–A♭–F–B♭ in any key) triggers the Coltrane ping. Great demo moment.

### Coach SSE request body

```ts
{
  context: "manuscript" | "greats" | "video" | "chart",
  note?: { note: string; octave: number },   // last detected note event
  notes_window?: any[],                       // recent NoteEvents (optional)
  instrument: string,                         // "alto_sax" etc.
  bpm?: number, key?: string,
  reference_slug?: string,                    // e.g. "charlie-parker"
  user_id?: string,
  question?: string                           // free-text ask (optional)
}
```

Consume with `fetch()` + `ReadableStream` (POST bodies rule out
`EventSource`): read chunks, split on `\n\n`, `JSON.parse` after `data: `.

### Env vars (Railway)

| Var | Purpose |
|---|---|
| `MOSS_PROJECT_ID` / `MOSS_PROJECT_KEY` | Moss cloud (falls back to built-in local search if absent) |
| `AI_PROVIDER`, `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`, `OPENAI_MODEL` | Coach LLM (stub without keys) |
| `BRIGHT_DATA`, `BRIGHTDATA_ZONE` | Web unlocker (jobs record `pending_no_key` without it) |
| `DATABASE_URL` (or `MOTHS_DB_URL`) | Railway Postgres; SQLite fallback |
| `CORS_ORIGINS` | Comma-list of frontend origins (default `*`) |
| `SIGNING_SECRET` | HMAC for `/api/public/brightdata/webhook` (`X-Signature` = SHA-256 hex of raw body) |
