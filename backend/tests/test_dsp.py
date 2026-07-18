import numpy as np
import pytest

from app.services.dsp_service import DSPService, yin_pitch

SAMPLE_RATE = 48000
FRAME = 2048


def sine(freq: float, n: int = FRAME, sr: int = SAMPLE_RATE, amp: float = 0.5):
    t = np.arange(n) / sr
    return (amp * np.sin(2 * np.pi * freq * t)).astype(np.float32)


@pytest.mark.parametrize("freq", [110.0, 220.0, 440.0, 660.0, 880.0, 1760.0])
def test_yin_detects_pure_sine(freq):
    result = yin_pitch(sine(freq), SAMPLE_RATE)
    assert result is not None
    detected, confidence = result
    assert detected == pytest.approx(freq, abs=max(1.0, freq * 0.005))
    assert confidence > 0.9


def test_yin_low_frequency_bari_range():
    # Bari sax low Ab is ~65 Hz — near fmin, needs the full window
    result = yin_pitch(sine(65.4, n=4096), SAMPLE_RATE)
    assert result is not None
    detected, _ = result
    assert detected == pytest.approx(65.4, abs=1.5)


def test_yin_on_noisy_sine():
    rng = np.random.default_rng(42)
    signal = sine(440.0) + rng.normal(0, 0.05, FRAME).astype(np.float32)
    result = yin_pitch(signal, SAMPLE_RATE)
    assert result is not None
    detected, confidence = result
    assert detected == pytest.approx(440.0, abs=3.0)
    assert confidence > 0.7


def test_yin_on_harmonic_rich_tone():
    # Sax-like: fundamental + strong harmonics. YIN must not octave-jump.
    f0 = 261.63
    t = np.arange(FRAME) / SAMPLE_RATE
    signal = (
        0.5 * np.sin(2 * np.pi * f0 * t)
        + 0.3 * np.sin(2 * np.pi * 2 * f0 * t)
        + 0.2 * np.sin(2 * np.pi * 3 * f0 * t)
    ).astype(np.float32)
    result = yin_pitch(signal, SAMPLE_RATE)
    assert result is not None
    detected, _ = result
    assert detected == pytest.approx(f0, abs=2.0)


def test_yin_rejects_white_noise():
    rng = np.random.default_rng(7)
    noise = rng.normal(0, 0.3, FRAME).astype(np.float32)
    result = yin_pitch(noise, SAMPLE_RATE)
    # Either no detection or very low confidence
    if result is not None:
        _, confidence = result
        assert confidence < 0.7


def test_dsp_service_gates_silence():
    dsp = DSPService(SAMPLE_RATE)
    silence = np.zeros(FRAME, dtype=np.float32)
    assert dsp.detect(silence) is None


def test_dsp_service_detects_through_filter():
    dsp = DSPService(SAMPLE_RATE)
    # Feed a couple of chunks so the filter state settles
    chunk = sine(440.0, n=FRAME * 3)
    filtered = dsp.filter_chunk(chunk)
    window = filtered[-FRAME:]
    result = dsp.detect(window)
    assert result is not None
    detected, confidence = result
    assert detected == pytest.approx(440.0, abs=2.0)
    assert confidence > 0.85


def test_dsp_service_gates_quiet_ambient():
    dsp = DSPService(SAMPLE_RATE)
    quiet = sine(440.0, amp=0.001)
    assert dsp.detect(quiet) is None
