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

## 5. Moss (placeholder — TBD)

The Moss integration is not yet specified. Slots where it can attach later
without rework:

- **Frontend tool:** add it as a component alongside the coach panel.
- **Backend capability:** it would appear as a new REST endpoint (`/api/...`)
  following the same JSON patterns; the AI service is already
  provider-agnostic (`AI_PROVIDER` env), so a new AI backend is a small change.

Keep the layout flexible enough to add one more panel/feature.
