"""Transposition service: concert pitch -> written pitch per instrument.

The written pitch is what the player reads; for a transposing instrument
the written note sounds lower (or higher) than notated. To show a player
what to finger for a given concert pitch:

    written_midi = concert_midi + offset

where `offset` is the number of semitones the instrument sounds *below*
written pitch. Example: alto sax (Eb) sounds a major sixth (9 semitones)
below written, so concert A4 (midi 69) is written F#5 (midi 78).

Adding an instrument family is one table row (tenor sax would be +14,
trumpet/Bb clarinet +2, French horn +7).
"""

from typing import Dict, List

from app.services.music_theory import midi_to_note

INSTRUMENTS: Dict[str, dict] = {
    "alto_sax": {
        "name": "Alto Saxophone",
        "key": "Eb",
        "offset": 9,
        "description": "Sounds a major 6th below written pitch",
    },
    "bari_sax": {
        "name": "Baritone Saxophone",
        "key": "Eb",
        "offset": 21,
        "description": "Sounds an octave plus a major 6th below written pitch",
    },
    "alto_clarinet": {
        "name": "Alto Clarinet",
        "key": "Eb",
        "offset": 9,
        "description": "Sounds a major 6th below written pitch",
    },
    "flute": {
        "name": "Flute",
        "key": "C",
        "offset": 0,
        "description": "Concert pitch (non-transposing)",
    },
    "violin": {
        "name": "Violin",
        "key": "C",
        "offset": 0,
        "description": "Concert pitch (non-transposing)",
    },
    "piano": {
        "name": "Piano",
        "key": "C",
        "offset": 0,
        "description": "Concert pitch (non-transposing)",
    },
}

_INTERVAL_NAMES = {
    0: "unison (no transposition)",
    2: "major 2nd",
    7: "perfect 5th",
    9: "major 6th",
    14: "an octave plus a major 2nd",
    21: "an octave plus a major 6th",
}


def is_supported(instrument: str) -> bool:
    return instrument in INSTRUMENTS


def list_instruments() -> List[dict]:
    return [{"id": key, **info} for key, info in INSTRUMENTS.items()]


def interval_name(instrument: str) -> str:
    offset = INSTRUMENTS[instrument]["offset"]
    return _INTERVAL_NAMES.get(offset, f"{offset} semitones")


def transpose(concert_midi: int, instrument: str) -> dict:
    """Concert MIDI number -> written note for the given instrument."""
    if instrument not in INSTRUMENTS:
        raise KeyError(f"unknown instrument: {instrument}")
    written_midi = concert_midi + INSTRUMENTS[instrument]["offset"]
    name, octave = midi_to_note(written_midi)
    return {"note": name, "octave": octave, "midi": written_midi}
