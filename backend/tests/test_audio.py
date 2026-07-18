import numpy as np

from app.services.audio_service import AudioService, normalize


def test_decode_float32_roundtrip():
    samples = np.array([0.1, -0.5, 0.9], dtype=np.float32)
    decoded = AudioService.decode(samples.tobytes())
    assert np.array_equal(decoded, samples)


def test_decode_truncates_partial_sample():
    samples = np.array([0.1, -0.5], dtype=np.float32)
    decoded = AudioService.decode(samples.tobytes() + b"\x00\x01")
    assert len(decoded) == 2


def test_feed_produces_overlapping_windows():
    audio = AudioService(frame_size=8, hop_size=4)
    samples = np.arange(16, dtype=np.float32)
    windows = list(audio.feed(samples))
    assert len(windows) == 3  # starts at 0, 4, 8
    assert np.array_equal(windows[0], np.arange(0, 8))
    assert np.array_equal(windows[1], np.arange(4, 12))
    assert np.array_equal(windows[2], np.arange(8, 16))


def test_feed_reassembles_across_chunks():
    audio = AudioService(frame_size=8, hop_size=4)
    first = list(audio.feed(np.arange(5, dtype=np.float32)))
    assert first == []
    second = list(audio.feed(np.arange(5, 10, dtype=np.float32)))
    assert len(second) == 1
    assert np.array_equal(second[0], np.arange(0, 8))


def test_normalize_peaks_at_one():
    window = np.array([0.0, 0.25, -0.5], dtype=np.float32)
    result = normalize(window)
    assert np.max(np.abs(result)) == 1.0


def test_normalize_passes_silence_through():
    silence = np.zeros(4, dtype=np.float32)
    assert np.array_equal(normalize(silence), silence)
