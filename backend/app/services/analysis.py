"""Real-time musical analysis over the detected-note stream.

Consumes note onsets (new MIDI values) and silence transitions from the
pitch pipeline and produces the contract's WebSocket events:

    phrase_boundary  — silence after >=3 notes ends a phrase
    tempo_lock       — BPM estimated from inter-onset intervals
    chord_guess      — rolling pitch-class window vs chord templates
    similarity_ping  — rolling interval n-grams vs the iconic-licks library

Pure math on already-detected notes — no LLM, no network, nothing added
to the real-time audio path.
"""

import statistics
import time
from typing import List, Optional

from app.db import load_seed
from app.services.music_theory import NOTE_NAMES

# chord-name suffix -> pitch-class template (relative to root)
CHORD_TEMPLATES = {
    "": (0, 4, 7),
    "m": (0, 3, 7),
    "7": (0, 4, 7, 10),
    "maj7": (0, 4, 7, 11),
    "m7": (0, 3, 7, 10),
    "dim": (0, 3, 6),
}

MAX_IOI = 2.0          # onsets farther apart than this don't inform tempo
PING_COOLDOWN = 10.0   # seconds between similarity pings
PHRASE_MIN_NOTES = 3
CONFIRM_WINDOWS = 2    # windows a new pitch must persist before it's an onset


def _load_licks() -> List[dict]:
    return load_seed("licks_seed.json")["licks"]


class Analyzer:
    def __init__(self, licks: Optional[List[dict]] = None):
        self.licks = licks if licks is not None else _load_licks()
        self.last_midi: Optional[int] = None
        self.last_onset_t: Optional[float] = None
        self.intervals: List[int] = []          # semitone steps between onsets
        self.iois: List[float] = []             # inter-onset intervals (s)
        self.pitch_classes: List[int] = []      # rolling window for chord guess
        self.phrase_notes = 0
        self.locked_bpm: Optional[float] = None
        self.last_chord: Optional[str] = None
        self.last_ping_t: Optional[float] = None
        self._stable_midi: Optional[int] = None
        self._candidate: Optional[int] = None
        self._candidate_count = 0

    # ---- per-window feed with onset debouncing ----------------------------

    def on_window(self, midi: int, t: Optional[float] = None) -> List[dict]:
        """Feed every accepted detection window; registers an onset only after
        a new pitch persists for CONFIRM_WINDOWS consecutive windows. This
        filters the one-window transition artifacts YIN produces at note
        boundaries (both on synthesized tones and real horns)."""
        t = time.monotonic() if t is None else t
        if midi == self._stable_midi:
            self._candidate = None
            self._candidate_count = 0
            return []
        if midi == self._candidate:
            self._candidate_count += 1
        else:
            self._candidate = midi
            self._candidate_count = 1
        if self._candidate_count >= CONFIRM_WINDOWS:
            self._stable_midi = midi
            self._candidate = None
            self._candidate_count = 0
            return self.on_onset(midi, t)
        return []

    # ---- events from a new note onset -------------------------------------

    def on_onset(self, midi: int, t: Optional[float] = None) -> List[dict]:
        t = time.monotonic() if t is None else t
        events: List[dict] = []

        if self.last_onset_t is not None:
            ioi = t - self.last_onset_t
            if 0.05 <= ioi <= MAX_IOI:
                self.iois.append(ioi)
                self.iois = self.iois[-16:]
        if self.last_midi is not None:
            self.intervals.append(midi - self.last_midi)
            self.intervals = self.intervals[-24:]

        self.last_midi = midi
        self.last_onset_t = t
        self.phrase_notes += 1
        self.pitch_classes.append(midi % 12)
        self.pitch_classes = self.pitch_classes[-8:]

        tempo = self._estimate_tempo()
        if tempo is not None:
            events.append(tempo)
        chord = self._guess_chord()
        if chord is not None:
            events.append(chord)
        ping = self._check_similarity(t)
        if ping is not None:
            events.append(ping)
        return events

    # ---- events from the voiced -> silence transition ---------------------

    def on_silence(self, t: Optional[float] = None) -> List[dict]:
        t = time.monotonic() if t is None else t
        events: List[dict] = []
        gap_ms = 0
        if self.last_onset_t is not None:
            gap_ms = int((t - self.last_onset_t) * 1000)
        if self.phrase_notes >= PHRASE_MIN_NOTES:
            events.append(
                {"type": "phrase_boundary", "at": round(t, 3), "notes_count": self.phrase_notes}
            )
        self.phrase_notes = 0
        # A re-attack of the same pitch after silence is a fresh onset
        self._stable_midi = None
        self._candidate = None
        self._candidate_count = 0
        events.append({"type": "silence", "duration_ms": gap_ms})
        return events

    # ---- tempo ------------------------------------------------------------

    def _estimate_tempo(self) -> Optional[dict]:
        if len(self.iois) < 4:
            return None
        median = statistics.median(self.iois)
        if median <= 0:
            return None
        bpm = 60.0 / median
        while bpm > 200:
            bpm /= 2
        while bpm < 60:
            bpm *= 2
        spread = statistics.pstdev(self.iois) / median
        confidence = max(0.0, min(1.0, 1.0 - spread))
        if confidence < 0.5:
            return None
        if self.locked_bpm is not None and abs(bpm - self.locked_bpm) < 3:
            return None
        self.locked_bpm = bpm
        return {"type": "tempo_lock", "bpm": round(bpm, 1), "confidence": round(confidence, 2)}

    # ---- chord guess ------------------------------------------------------

    def _guess_chord(self) -> Optional[dict]:
        distinct = set(self.pitch_classes)
        if len(distinct) < 3:
            return None
        # Recency-weighted pitch-class histogram
        weights = [0.0] * 12
        for age, pc in enumerate(reversed(self.pitch_classes)):
            weights[pc] += 1.0 / (1 + 0.25 * age)
        total = sum(weights)
        best_symbol, best_score = None, 0.0
        for root in range(12):
            for suffix, template in CHORD_TEMPLATES.items():
                template_pcs = [(root + step) % 12 for step in template]
                covered = sum(weights[pc] for pc in template_pcs)
                coverage = covered / total  # how much of what was played fits
                completeness = sum(1 for pc in template_pcs if weights[pc] > 0) / len(
                    template
                )  # how much of the chord was actually played
                score = coverage * (0.5 + 0.5 * completeness)
                if score > best_score:
                    best_score = score
                    best_symbol = f"{NOTE_NAMES[root]}{suffix}"
        if best_symbol is None or best_score < 0.7:
            return None
        if best_symbol == self.last_chord:
            return None
        self.last_chord = best_symbol
        return {
            "type": "chord_guess",
            "symbol": best_symbol,
            "confidence": round(min(best_score, 1.0), 2),
        }

    # ---- similarity ping --------------------------------------------------

    def _check_similarity(self, t: float) -> Optional[dict]:
        if self.last_ping_t is not None and t - self.last_ping_t < PING_COOLDOWN:
            return None
        for lick in self.licks:
            pattern = lick["intervals"]
            n = len(pattern)
            if len(self.intervals) < n:
                continue
            window = self.intervals[-n:]
            matches = sum(1 for a, b in zip(window, pattern) if a == b)
            score = matches / n
            if score >= lick.get("min_score", 1.0):
                self.last_ping_t = t
                return {
                    "type": "similarity_ping",
                    "master_slug": lick["master_slug"],
                    "solo": lick["solo"],
                    "score": round(score, 2),
                }
        return None
