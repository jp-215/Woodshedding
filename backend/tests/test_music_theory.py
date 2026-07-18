import pytest

from app.services.music_theory import (
    analyze_frequency,
    freq_to_midi_float,
    midi_to_freq,
    midi_to_note,
    note_label,
)


def test_a440_is_a4():
    result = analyze_frequency(440.0)
    assert result == {"note": "A", "octave": 4, "midi": 69, "cents": 0}


def test_middle_c():
    result = analyze_frequency(261.63)
    assert result["note"] == "C"
    assert result["octave"] == 4
    assert result["midi"] == 60
    assert abs(result["cents"]) <= 1


def test_sharp_frequency_gives_positive_cents():
    # 445 Hz is ~19.6 cents sharp of A4
    result = analyze_frequency(445.0)
    assert result["note"] == "A"
    assert result["cents"] == 20


def test_flat_frequency_gives_negative_cents():
    result = analyze_frequency(435.0)
    assert result["note"] == "A"
    assert result["cents"] == -20


def test_midi_note_roundtrip():
    assert midi_to_note(60) == ("C", 4)
    assert midi_to_note(69) == ("A", 4)
    assert midi_to_note(78) == ("F#", 5)
    assert note_label(78) == "F#5"


def test_freq_midi_roundtrip():
    for midi in [40, 60, 69, 78, 90]:
        assert freq_to_midi_float(midi_to_freq(midi)) == pytest.approx(midi)


def test_invalid_frequency_raises():
    with pytest.raises(ValueError):
        freq_to_midi_float(0)
    with pytest.raises(ValueError):
        freq_to_midi_float(-100)
