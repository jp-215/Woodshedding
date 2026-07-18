import pytest

from app.services import transposition


def test_concert_a_to_alto_sax_written_f_sharp():
    # The canonical example: concert A4 -> alto sax written F#5
    written = transposition.transpose(69, "alto_sax")
    assert written == {"note": "F#", "octave": 5, "midi": 78}


def test_bari_sax_adds_an_octave():
    written = transposition.transpose(69, "bari_sax")
    assert written == {"note": "F#", "octave": 6, "midi": 90}


def test_alto_clarinet_matches_alto_sax_interval():
    assert transposition.transpose(69, "alto_clarinet") == transposition.transpose(
        69, "alto_sax"
    )


@pytest.mark.parametrize("instrument", ["flute", "violin", "piano"])
def test_concert_instruments_are_identity(instrument):
    written = transposition.transpose(69, instrument)
    assert written == {"note": "A", "octave": 4, "midi": 69}


def test_octave_boundary():
    # Concert E4 (midi 64) + 9 = C#5 (midi 73) on alto sax
    written = transposition.transpose(64, "alto_sax")
    assert written == {"note": "C#", "octave": 5, "midi": 73}


def test_unknown_instrument_raises():
    with pytest.raises(KeyError):
        transposition.transpose(69, "kazoo")


def test_list_instruments_contains_defaults():
    ids = {inst["id"] for inst in transposition.list_instruments()}
    assert {"alto_sax", "bari_sax", "alto_clarinet", "flute", "violin", "piano"} <= ids


def test_interval_names():
    assert transposition.interval_name("alto_sax") == "major 6th"
    assert transposition.interval_name("bari_sax") == "an octave plus a major 6th"
    assert transposition.interval_name("piano") == "unison (no transposition)"
