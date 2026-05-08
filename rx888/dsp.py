"""DSP for the spectrum analyzer.

The RX-888 streams 16-bit signed real samples in HF (direct sampling) mode
and 16-bit IQ (interleaved I,Q) in VHF mode.  This module turns those bytes
into a calibrated power spectrum.
"""
from __future__ import annotations

import threading
from collections import deque
from dataclasses import dataclass
from typing import Optional

import numpy as np
from scipy.signal import get_window

# Window cache, keyed by (name, n)
_WINDOW_CACHE: dict[tuple[str, int], np.ndarray] = {}

WINDOW_TYPES = ("hann", "hamming", "blackman", "blackmanharris",
                "flattop", "rectangular", "kaiser")


def _window(name: str, n: int) -> np.ndarray:
    key = (name, n)
    w = _WINDOW_CACHE.get(key)
    if w is None:
        if name == "rectangular":
            w = np.ones(n, dtype=np.float32)
        elif name == "kaiser":
            w = get_window(("kaiser", 8.6), n).astype(np.float32)
        else:
            w = get_window(name, n).astype(np.float32)
        _WINDOW_CACHE[key] = w
    return w


@dataclass
class SpectrumConfig:
    fft_size: int = 8192
    window: str = "hann"
    averages: int = 4              # exponential moving average factor
    is_iq: bool = False            # True for VHF mode (IQ samples)
    sample_rate: float = 64e6
    center_freq: float = 0.0       # Hz, used to label the X axis


class SpectrumProcessor:
    """Convert raw USB byte buffers into averaged dBFS spectra."""

    def __init__(self, cfg: SpectrumConfig) -> None:
        self.cfg = cfg
        self._lock = threading.Lock()
        self._avg: Optional[np.ndarray] = None
        self._buffer = bytearray()       # leftover bytes between calls
        self._latest_spectrum: Optional[np.ndarray] = None
        self._latest_freqs: Optional[np.ndarray] = None
        # 16-bit ADC full-scale used for dBFS calibration
        self._fs = float(2 ** 15)

    # --------------------------------------------------------- config
    def update_config(self, **kwargs) -> None:
        with self._lock:
            for k, v in kwargs.items():
                if hasattr(self.cfg, k):
                    setattr(self.cfg, k, v)
            self._avg = None  # discard stale averages
            self._buffer.clear()

    # --------------------------------------------------------- ingest
    def feed(self, raw: bytes) -> None:
        """Accumulate bytes from the USB stream and process complete frames."""
        with self._lock:
            self._buffer.extend(raw)
            cfg = self.cfg
            bytes_per_sample = 4 if cfg.is_iq else 2  # 2 x int16 vs 1 x int16
            samples_per_fft = cfg.fft_size
            frame_bytes = samples_per_fft * bytes_per_sample

            while len(self._buffer) >= frame_bytes:
                chunk = bytes(self._buffer[:frame_bytes])
                del self._buffer[:frame_bytes]
                self._process_frame(chunk)

    def _process_frame(self, chunk: bytes) -> None:
        cfg = self.cfg
        if cfg.is_iq:
            arr = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
            iq = arr[0::2] + 1j * arr[1::2]
            iq = iq / self._fs
            win = _window(cfg.window, cfg.fft_size)
            spec = np.fft.fftshift(np.fft.fft(iq * win))
            freqs = np.fft.fftshift(np.fft.fftfreq(cfg.fft_size,
                                                    d=1.0 / cfg.sample_rate))
            freqs = freqs + cfg.center_freq
        else:
            arr = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
            arr = arr / self._fs
            win = _window(cfg.window, cfg.fft_size)
            spec = np.fft.rfft(arr * win)
            freqs = np.fft.rfftfreq(cfg.fft_size, d=1.0 / cfg.sample_rate)

        # Power spectrum (dBFS), correcting for window energy
        win_norm = (win ** 2).sum()
        psd = (np.abs(spec) ** 2) / max(win_norm, 1e-12)
        psd_db = 10.0 * np.log10(psd + 1e-20)

        if self._avg is None or self._avg.shape != psd_db.shape:
            self._avg = psd_db
        else:
            alpha = 1.0 / max(1, self.cfg.averages)
            self._avg = (1 - alpha) * self._avg + alpha * psd_db

        self._latest_spectrum = self._avg.copy()
        self._latest_freqs = freqs

    # --------------------------------------------------------- read-out
    def latest(self) -> tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """Return (frequencies_hz, power_db) of the last computed spectrum."""
        with self._lock:
            if self._latest_spectrum is None:
                return None, None
            return self._latest_freqs, self._latest_spectrum
