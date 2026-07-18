"""Music theory service: frequency -> MIDI -> note name / octave / cents.

Pure functions, equal temperament, A4 = 440 Hz.
"""

import math
from typing import Tuple

NOTE_NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"]

A4_MIDI = 69
A4_FREQ = 440.0


def freq_to_midi_float(frequency: float) -> float:
    """Exact (fractional) MIDI number for a frequency."""
    if frequency <= 0:
        raise ValueError(f"frequency must be positive, got {frequency}")
    return A4_MIDI + 12.0 * math.log2(frequency / A4_FREQ)


def midi_to_freq(midi: float) -> float:
    return A4_FREQ * 2.0 ** ((midi - A4_MIDI) / 12.0)


def midi_to_note(midi: int) -> Tuple[str, int]:
    """MIDI number -> (note name, octave). MIDI 60 = C4."""
    return NOTE_NAMES[midi % 12], midi // 12 - 1


def note_label(midi: int) -> str:
    name, octave = midi_to_note(midi)
    return f"{name}{octave}"


def analyze_frequency(frequency: float) -> dict:
    """Full analysis of a detected frequency.

    Returns note name, octave, MIDI number, and cents deviation
    (-50..+50) from the nearest tempered pitch.
    """
    midi_float = freq_to_midi_float(frequency)
    midi = round(midi_float)
    cents = round((midi_float - midi) * 100)
    name, octave = midi_to_note(midi)
    return {
        "note": name,
        "octave": octave,
        "midi": midi,
        "cents": cents,
    }
