"""Onset debouncing: transition artifacts must not register as onsets."""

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


def feed(analyzer, midis, start=100.0, dt=0.02):
    events = []
    for i, m in enumerate(midis):
        events += analyzer.on_window(m, t=start + i * dt)
    return events


def test_single_window_artifacts_are_ignored():
    analyzer = Analyzer(licks=LICKS)
    # Real YIN output at note boundaries: stable runs with 1-window blips
    windows = (
        [65] * 5 + [67] + [68] * 5 + [66] + [65] * 5 + [46] + [70] * 5
    )
    events = feed(analyzer, windows)
    pings = [e for e in events if e["type"] == "similarity_ping"]
    assert pings, "debounced onsets should still match the lick"
    assert pings[0]["master_slug"] == "john-coltrane"
    # Interval history must be exactly the clean motif
    assert analyzer.intervals == [3, -3, 5]


def test_two_window_change_registers():
    analyzer = Analyzer(licks=[])
    feed(analyzer, [60] * 3 + [64] * 2)
    assert analyzer._stable_midi == 64
    assert analyzer.intervals == [4]


def test_reattack_after_silence_counts_as_onset():
    analyzer = Analyzer(licks=[])
    feed(analyzer, [60] * 3)
    analyzer.on_silence(t=200.0)
    events = feed(analyzer, [60] * 3, start=201.0)
    # Same pitch again after silence: registered as a new onset (phrase count 1)
    assert analyzer.phrase_notes == 1
    assert analyzer._stable_midi == 60
    assert not [e for e in events if e["type"] == "similarity_ping"]
