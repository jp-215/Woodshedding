"""Unit tests for the real-time musical analysis engine."""

from app.services.analysis import Analyzer

LICKS = [
    {
        "id": "lick-love-supreme",
        "master_slug": "john-coltrane",
        "solo": "Acknowledgement (A Love Supreme)",
        "label": "A Love Supreme motif",
        "intervals": [3, -3, 5],
        "min_score": 1.0,
    }
]


def events_of(events, kind):
    return [e for e in events if e["type"] == kind]


def test_similarity_ping_on_love_supreme():
    analyzer = Analyzer(licks=LICKS)
    all_events = []
    # F4, Ab4, F4, Bb4 — intervals +3, -3, +5
    for i, midi in enumerate([65, 68, 65, 70]):
        all_events += analyzer.on_onset(midi, t=100.0 + i * 0.4)
    pings = events_of(all_events, "similarity_ping")
    assert len(pings) == 1
    assert pings[0]["master_slug"] == "john-coltrane"
    assert pings[0]["score"] == 1.0


def test_similarity_is_transposition_invariant():
    analyzer = Analyzer(licks=LICKS)
    all_events = []
    # Same motif up a fourth: Bb4, Db5, Bb4, Eb5
    for i, midi in enumerate([70, 73, 70, 75]):
        all_events += analyzer.on_onset(midi, t=100.0 + i * 0.4)
    assert events_of(all_events, "similarity_ping")


def test_similarity_cooldown():
    analyzer = Analyzer(licks=LICKS)
    all_events = []
    for i, midi in enumerate([65, 68, 65, 70, 65, 68, 65, 70]):
        all_events += analyzer.on_onset(midi, t=100.0 + i * 0.4)
    # Second occurrence lands within the 10 s cooldown — only one ping
    assert len(events_of(all_events, "similarity_ping")) == 1


def test_no_ping_for_random_line():
    analyzer = Analyzer(licks=LICKS)
    all_events = []
    for i, midi in enumerate([60, 62, 64, 65, 67, 69]):
        all_events += analyzer.on_onset(midi, t=100.0 + i * 0.4)
    assert not events_of(all_events, "similarity_ping")


def test_tempo_lock_at_120_bpm():
    analyzer = Analyzer(licks=[])
    all_events = []
    # Onsets every 0.5 s = 120 BPM
    for i, midi in enumerate([60, 62, 60, 63, 60, 64]):
        all_events += analyzer.on_onset(midi, t=50.0 + i * 0.5)
    locks = events_of(all_events, "tempo_lock")
    assert locks, "expected a tempo_lock event"
    assert abs(locks[0]["bpm"] - 120.0) < 2
    assert locks[0]["confidence"] > 0.8


def test_tempo_not_locked_on_erratic_timing():
    analyzer = Analyzer(licks=[])
    all_events = []
    times = [10.0, 10.2, 11.5, 11.6, 13.0, 13.1]
    for midi, t in zip([60, 62, 64, 65, 67, 69], times):
        all_events += analyzer.on_onset(midi, t=t)
    assert not events_of(all_events, "tempo_lock")


def test_chord_guess_c_major():
    analyzer = Analyzer(licks=[])
    all_events = []
    # C-E-G arpeggio twice
    for i, midi in enumerate([60, 64, 67, 60, 64, 67]):
        all_events += analyzer.on_onset(midi, t=20.0 + i * 0.3)
    chords = events_of(all_events, "chord_guess")
    assert chords, "expected a chord_guess event"
    assert chords[-1]["symbol"] == "C"
    assert chords[-1]["confidence"] >= 0.7


def test_chord_guess_dominant_seventh():
    analyzer = Analyzer(licks=[])
    all_events = []
    # G7: G-B-D-F
    for i, midi in enumerate([55, 59, 62, 65, 55, 59, 62, 65]):
        all_events += analyzer.on_onset(midi, t=20.0 + i * 0.3)
    chords = events_of(all_events, "chord_guess")
    assert chords
    assert chords[-1]["symbol"] in ("G7", "G")


def test_phrase_boundary_after_three_notes():
    analyzer = Analyzer(licks=[])
    for i, midi in enumerate([60, 62, 64]):
        analyzer.on_onset(midi, t=30.0 + i * 0.3)
    events = analyzer.on_silence(t=31.5)
    boundaries = events_of(events, "phrase_boundary")
    assert len(boundaries) == 1
    assert boundaries[0]["notes_count"] == 3
    silences = events_of(events, "silence")
    assert len(silences) == 1
    assert silences[0]["duration_ms"] > 0


def test_no_phrase_boundary_for_short_blips():
    analyzer = Analyzer(licks=[])
    analyzer.on_onset(60, t=30.0)
    events = analyzer.on_silence(t=30.5)
    assert not events_of(events, "phrase_boundary")
    assert events_of(events, "silence")
