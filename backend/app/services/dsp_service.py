"""DSP service: noise gate, band-pass filtering, and YIN pitch detection.

YIN (de Cheveigne & Kawahara, 2002) is implemented from scratch with
numpy. It is a time-domain autocorrelation-family method and the most
accurate fundamental-frequency estimator for monophonic signals:

    1. difference function d(tau)
    2. cumulative mean normalized difference function (CMNDF)
    3. absolute threshold — first dip below threshold
    4. parabolic interpolation for sub-sample precision

The difference function is computed in O(n log n) via FFT
autocorrelation rather than the naive O(n^2) loop, keeping the
real-time path cheap (~2048-sample windows).
"""

from typing import Optional, Tuple

import numpy as np
from scipy.signal import butter, sosfilt, sosfilt_zi

from app.config import settings


def _difference_function(x: np.ndarray, tau_max: int) -> np.ndarray:
    """d(tau) = sum_{j=0}^{n-tau-1} (x[j] - x[j+tau])^2 for tau in [0, tau_max)."""
    n = len(x)
    x = x.astype(np.float64)
    # Linear autocorrelation r[tau] = sum_j x[j] * x[j+tau] via FFT
    f = np.fft.rfft(x, 2 * n)
    acf = np.fft.irfft(f * np.conj(f))[:tau_max]
    # Cumulative energies of the two shifted segments
    energy = np.concatenate(([0.0], np.cumsum(x * x)))
    taus = np.arange(tau_max)
    head = energy[n - taus]              # sum of x[0..n-tau-1]^2
    tail = energy[n] - energy[taus]      # sum of x[tau..n-1]^2
    d = head + tail - 2.0 * acf
    return np.maximum(d, 0.0)  # numerical noise can dip below zero


def _cmndf(d: np.ndarray) -> np.ndarray:
    """Cumulative mean normalized difference function. d'(0) = 1."""
    cmndf = np.ones_like(d)
    running_sum = np.cumsum(d[1:])
    taus = np.arange(1, len(d))
    with np.errstate(divide="ignore", invalid="ignore"):
        cmndf[1:] = np.where(running_sum > 0, d[1:] * taus / running_sum, 1.0)
    return cmndf


def _parabolic_interpolation(d: np.ndarray, tau: int) -> float:
    """Refine the minimum at integer lag `tau` to a fractional lag."""
    if tau <= 0 or tau >= len(d) - 1:
        return float(tau)
    a, b, c = d[tau - 1], d[tau], d[tau + 1]
    denom = a - 2 * b + c
    if denom == 0:
        return float(tau)
    return tau + 0.5 * (a - c) / denom


def yin_pitch(
    frame: np.ndarray,
    sample_rate: int,
    fmin: float = None,
    fmax: float = None,
    threshold: float = None,
) -> Optional[Tuple[float, float]]:
    """Detect the fundamental frequency of a frame.

    Returns (frequency_hz, confidence) or None if no pitch is found.
    Confidence is 1 - CMNDF(tau): near 1.0 for a clean periodic signal.
    """
    fmin = fmin or settings.fmin
    fmax = fmax or settings.fmax
    threshold = threshold or settings.yin_threshold

    n = len(frame)
    tau_min = max(2, int(sample_rate / fmax))
    tau_max = min(int(sample_rate / fmin) + 1, n // 2)
    if tau_min >= tau_max:
        return None

    d = _difference_function(frame, tau_max)
    cmndf = _cmndf(d)

    # Absolute threshold: first tau whose CMNDF dips below the threshold,
    # then walk down to the bottom of that dip.
    tau = None
    for t in range(tau_min, tau_max):
        if cmndf[t] < threshold:
            while t + 1 < tau_max and cmndf[t + 1] < cmndf[t]:
                t += 1
            tau = t
            break
    if tau is None:
        # No dip below threshold — fall back to the global minimum, which
        # yields a low-confidence estimate the caller can filter out.
        tau = int(np.argmin(cmndf[tau_min:tau_max])) + tau_min

    confidence = float(1.0 - cmndf[tau])
    refined_tau = _parabolic_interpolation(cmndf, tau)
    if refined_tau <= 0:
        return None
    frequency = sample_rate / refined_tau
    if not (fmin <= frequency <= fmax):
        return None
    return frequency, confidence


class DSPService:
    """Per-connection DSP chain: stateful band-pass filter + gate + YIN.

    The Butterworth filter keeps state (zi) across chunks so there are no
    discontinuities at chunk boundaries.
    """

    def __init__(self, sample_rate: int):
        self.sample_rate = sample_rate
        nyquist = sample_rate / 2.0
        low = settings.fmin / nyquist
        high = min(settings.fmax / nyquist, 0.99)
        self._sos = butter(4, [low, high], btype="bandpass", output="sos")
        self._zi = sosfilt_zi(self._sos) * 0.0

    def filter_chunk(self, samples: np.ndarray) -> np.ndarray:
        """Band-pass an incoming chunk, preserving filter state."""
        filtered, self._zi = sosfilt(self._sos, samples, zi=self._zi)
        return filtered.astype(np.float32)

    def detect(self, window: np.ndarray) -> Optional[Tuple[float, float]]:
        """Noise-gate then YIN a full analysis window."""
        rms = float(np.sqrt(np.mean(window**2)))
        if rms < settings.rms_gate:
            return None
        # Peak-normalize after the gate (gating must see true levels; YIN's
        # CMNDF is amplitude-invariant but normalizing keeps numerics tidy).
        peak = float(np.max(np.abs(window)))
        if peak > 1e-9:
            window = window / peak
        return yin_pitch(window, self.sample_rate)
