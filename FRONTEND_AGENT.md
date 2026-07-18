# Woodshedding — Frontend Build Brief (for the Lovable agent)

You are building the React + TypeScript frontend for **Woodshedding**, a
real-time AI music practice app for jazz musicians. The backend is live,
verified, and deployed on Railway. This document is the complete contract —
every endpoint, every event, every shape you need. Build against it exactly.

## The product in one paragraph

A musician plays their instrument into the mic. The app detects the pitch in
real time (YIN algorithm, backend-side), shows the **written note for their
transposing instrument** (alto sax default: concert A → written F#), a tuner
needle, live tempo/chord readouts — and occasionally a magic toast: *"You just
played something Coltrane-like"*. Around that core: profile pages for 21 jazz
masters, a videos tab, a global command-K semantic search (Moss vector DB),
and a streaming AI coach ("Bird") with citation chips and text-to-speech.

## Configuration

Exactly one constant:

```ts
const BACKEND_URL = import.meta.env.VITE_BACKEND_URL ?? "http://localhost:8000";
const WS_URL = BACKEND_URL.replace(/^http/, "ws") + "/ws/pitch";
```

Production: `https://<service>.up.railway.app` → `wss://.../ws/pitch`
(must be `wss` — the app is served over https). CORS is open.

`GET /health` → `{status, ai, moss}` — show a small status dot
(`moss: "cloud"` and `ai: "openai"` mean full power; `"stub"`/`"local"` mean
degraded-but-working).

---

## 1. Live pitch screen (the core)

### Audio capture

```ts
const stream = await navigator.mediaDevices.getUserMedia({
  audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: false },
});
const ctx = new AudioContext();               // do NOT force a sampleRate
await ctx.audioWorklet.addModule(workletUrl); // worklet accumulates 8×128 = 1024 samples
const source = ctx.createMediaStreamSource(stream);
const node = new AudioWorkletNode(ctx, "pcm-forwarder");
node.port.onmessage = (e) => ws.readyState === 1 && ws.send(e.data); // Float32Array buffer
source.connect(node);
```

Worklet (`pcm-forwarder`): collect `input[0][0]` (128-sample Float32 quanta)
into a 1024-sample buffer, `postMessage(buffer, [buffer.buffer])`, repeat.

### WebSocket protocol

1. Connect to `WS_URL`, then send **one JSON text frame**:
   `{"type":"config","sample_rate":ctx.sampleRate,"instrument":"alto_sax"}`
2. Wait for `{"type":"ready",...}`, then stream **binary** Float32 PCM frames.
3. Switch instrument anytime: `{"type":"set_instrument","instrument":"bari_sax"}`
   (no reconnect needed; server acks with another `ready`).
4. Reconnect on drop with backoff (1s→2s→4s, cap 10s); re-send config after.

### Events you receive (JSON text frames)

```jsonc
// The main event — drives the whole screen
{"type":"note", "frequency":440.01, "confidence":0.998, "cents":-3,
 "concert":{"note":"A","octave":4,"midi":69},
 "written":{"note":"F#","octave":5,"midi":78}, "instrument":"alto_sax"}

{"type":"silence", "duration_ms":468}                      // fade the display; good moment for Bird to speak
{"type":"phrase_boundary", "at":123.456, "notes_count":8}  // a musical phrase just ended
{"type":"tempo_lock", "bpm":135.0, "confidence":0.87}      // auto-detected BPM (re-emits when it shifts ≥3)
{"type":"chord_guess", "symbol":"Dm7", "confidence":0.81}  // rolling harmonic context (emits on change)
{"type":"similarity_ping", "master_slug":"john-coltrane",
 "solo":"Acknowledgement (A Love Supreme)", "score":1.0}   // THE moment — big celebratory toast
{"type":"ready", "instrument":"..."}                       // config/switch ack
{"type":"error", "message":"..."}                          // show a toast
```

Notes arrive on pitch change and at most every 100 ms while held (use those
re-emits to animate the tuner needle from `cents`, range −50..+50, green near 0).

### UI for this screen

- **Hero:** the *written* note, huge (it's the answer the musician wants).
  Concert note + frequency small beneath. Dim everything when `confidence < 0.8`.
- **Tuner needle** from `cents`; **BPM chip** from `tempo_lock`; **chord chip**
  from `chord_guess`; fade on `silence`.
- **Similarity toast:** on `similarity_ping`, show e.g. *"🎷 You sound like
  Coltrane — Acknowledgement (A Love Supreme)"* linking to
  `/greats/john-coltrane`. Pings have a 10 s cooldown server-side, so every
  one deserves fanfare.
- **Note history rail** (recent notes) — raw material for transcribing.
- States: mic permission ask/denied, connecting, live, reconnecting.

**Demo script:** playing F–A♭–F–B♭ (the A Love Supreme motif, any key/octave)
triggers the Coltrane ping. Also seeded: Blue Monk chromatic walk-up,
Salt Peanuts octave leaps, So What, Now's the Time, Take Five, St. Thomas.

---

## 2. Instrument picker

`GET /api/instruments` → `[{id, name, key, offset, description}]`.
Default `alto_sax`. On change, send `set_instrument` over the open WS.

---

## 3. Command-K global search (Moss-powered)

`POST /api/search` with `{query: string, collections?: ["masters","lessons","transcripts"], k?: 8}` →

```jsonc
{"results":[{"collection":"masters","id":"ben-webster","title":"Ben Webster",
  "snippet":"Ben Webster — tenor sax, 1930s–1973. The Brute and the Beautiful...",
  "score":1.0,"payload":{"slug":"ben-webster","url":"https://en.wikipedia.org/wiki/Ben_Webster",
  "instrument":"tenor sax","era":"1930s–1973","tagline":"..."}}]}
```

Semantic — "who had the most beautiful breathy ballad tone" correctly returns
Ben Webster first. Route master hits to `/greats/{payload.slug}`, lesson hits
to an inline reader panel. Debounce ~250 ms.

---

## 4. The Greats (profile pages)

- `GET /api/greats` → cards `[{slug, name, instrument, era, hero_image, tagline}]`
- `GET /api/greats/:slug` → full profile: `bio`, `techniques[{title,body}]`,
  `famous_solos[{title,album,year,youtube_url}]`, `quotes[{text,source}]`,
  `influences[{slug,name}]` (link them!), `gear[]`,
  `recommended_listens[{title,url}]`, `gallery[]`, `wiki_url`,
  `sources[{title,url,scraped_at}]`
- `GET /api/greats/:slug/related?limit=6` → vector-similar masters with
  `score` — the "If you like X" rail
- `GET /api/greats/:slug/media` → `{videos[], articles[], interviews[]}`

Page layout: hero image + tagline, bio, technique cards, famous-solos list
with play links, quote pull-outs, influence chips, related rail, video reel,
and an **"Ask Bird about {name}"** button that opens the coach with
`reference_slug` set.

404s return `{detail}` with status 404 — show a friendly not-found.

---

## 5. Videos tab

- `GET /api/videos?query=&artist=&topic=&cursor=` →
  `{items: VideoItem[], next_cursor}` — infinite scroll: pass `next_cursor`
  back verbatim; `null` means end. `artist` takes a master slug.
- `GET /api/videos/trending?instrument=` → curated feed
- `GET /api/videos/:id` → item + `transcript` + `chapters`
- `POST /api/videos/refresh` → triggers a Bright Data scrape job

```ts
type VideoItem = {
  id: string; title: string; channel: string; thumbnail: string;
  duration: number; url: string; published_at: string; tags: string[];
  transcript_excerpt?: string; master_slug?: string | null;
};
```

Each card: thumbnail, title, duration, transcript excerpt, master chip
(links to the profile), and an **"Ask Bird about this clip"** button
(coach with `context: "video"`).

---

## 6. Bird — the streaming AI coach (SSE)

`POST /api/coach` — **Server-Sent Events over a POST**, so use `fetch` +
ReadableStream (EventSource can't POST):

```ts
type CoachEvent =
  | { type: "retrieval"; sources: { title: string; url: string; snippet: string }[] }
  | { type: "delta"; text: string }
  | { type: "phrase"; text: string }
  | { type: "suggestion"; label: string;
      action: { kind: "midi"; payload: { intervals: number[]; master_slug: string; solo: string } } }
  | { type: "done" };

async function askBird(body: CoachRequest, onEvent: (e: CoachEvent) => void) {
  const res = await fetch(`${BACKEND_URL}/api/coach`, {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const reader = res.body!.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buf += decoder.decode(value, { stream: true });
    const frames = buf.split("\n\n");
    buf = frames.pop()!;
    for (const f of frames)
      if (f.startsWith("data: ")) onEvent(JSON.parse(f.slice(6)));
  }
}
```

Request body:

```ts
type CoachRequest = {
  context: "manuscript" | "greats" | "video" | "chart";
  note?: { note: string; octave: number };  // last detected note event
  notes_window?: unknown[];                  // recent note events (optional)
  instrument: string;                        // "alto_sax"
  bpm?: number; key?: string;
  reference_slug?: string;                   // e.g. "charlie-parker"
  user_id?: string; question?: string;       // free-text ask
};
```

**Guaranteed event order:** `retrieval` first → `delta`* → `phrase`* →
`suggestion?` → `done`.

UI: render `retrieval.sources` as pill links **above** the answer the moment
they arrive (they come before any text); append `delta`s to the streaming
answer; speak each `phrase` with
`speechSynthesis.speak(new SpeechSynthesisUtterance(text))` — that's the
voice-agent experience; render `suggestion` as a "Try this lick" button
(payload is semitone intervals — display or play them). The stream always
completes even if the backend has no LLM key (built-in coach text), so never
special-case failures.

Trigger points: an "Explain this note" button on the pitch screen (sends the
last note event), "Ask Bird" on greats/video pages (sets `reference_slug` /
`context`), and a free-text question box. Auto-prompting Bird after a
`silence` event with `duration_ms > 2000` is a nice touch.

---

## 7. Admin: scrape status (low priority)

`GET /api/scrape/jobs` → `[{id, target, query, status, detail, created_at, updated_at}]`
(status: `queued | pending_no_key | fetched | error`), and
`POST /api/scrape/enqueue` with `{target: "wikipedia"|"youtube"|"allaboutjazz"|"google", query}`.
A simple table page behind a `/admin` route is plenty.

---

## Known data caveats (shapes are final)

- `hero_image`/`thumbnail` are placehold.co placeholder cards and
  `url`/`youtube_url` are YouTube **search** links until Bright Data
  enrichment replaces them. Shapes won't change — build the real UI now.
- Deferred endpoints (don't build against yet): `/api/me/solos`,
  `/api/transcribe`.

## Backend verification status (so you can trust this doc)

76 backend tests passing. Verified live in the production-equivalent Docker
container: Moss cloud search (`moss: "cloud"`), SSE coach with real retrieval
citations, and the full WebSocket pipeline — including a real-audio test that
played the A Love Supreme motif and received the Coltrane `similarity_ping`
(score 1.0), `tempo_lock`, `chord_guess`, `phrase_boundary`, and
`silence` events.
