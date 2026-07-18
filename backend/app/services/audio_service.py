"""Audio service: receives raw microphone frames, buffers, windows, normalizes.

The browser (Web Audio API) sends raw Float32 PCM over the WebSocket in
arbitrary chunk sizes; this service reassembles them into fixed analysis
windows with 50% overlap.

Note on windowing: a Hann taper is standard for spectral (FFT-based)
analysis, but YIN is a time-domain method and performs best on the
untapered signal — tapering amplitude-modulates the frame and degrades
the difference function. We therefore peak-normalize each analysis
window but leave it untapered for YIN. `hann()` is provided for any
future spectral features (e.g. a visualizer endpoint).
"""

import numpy as np

from app.config import settings


def hann(size: int) -> np.ndarray:
    return np.hanning(size).astype(np.float32)


def normalize(window: np.ndarray) -> np.ndarray:
    """Peak-normalize to [-1, 1]. Silence passes through unchanged."""
    peak = float(np.max(np.abs(window)))
    if peak < 1e-9:
        return window
    return window / peak


class AudioService:
    """Per-connection ring buffer producing overlapping analysis windows."""

    def __init__(self, frame_size: int = None, hop_size: int = None):
        self.frame_size = frame_size or settings.frame_size
        self.hop_size = hop_size or settings.hop_size
        self._buffer = np.zeros(0, dtype=np.float32)

    @staticmethod
    def decode(data: bytes) -> np.ndarray:
        """Raw little-endian Float32 PCM bytes -> numpy array."""
        # Truncate any trailing partial sample rather than crashing.
        usable = len(data) - (len(data) % 4)
        return np.frombuffer(data[:usable], dtype=np.float32)

    def feed(self, samples: np.ndarray):
        """Append samples; yield full analysis windows as they become available."""
        self._buffer = np.concatenate([self._buffer, samples.astype(np.float32)])
        while len(self._buffer) >= self.frame_size:
            window = self._buffer[: self.frame_size].copy()
            self._buffer = self._buffer[self.hop_size :]
            yield window

    def reset(self):
        self._buffer = np.zeros(0, dtype=np.float32)
