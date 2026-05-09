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
    is_iq: bool = False            # unused — kept for API compat
    sample_rate: float = 64e6
    center_freq: float = 0.0       # Hz: 0 for HF, tuner LO for VHF
    if_freq: float = 0.0           # Hz: 0 for HF, ~4.57 MHz for VHF (R820T2 IF)


class SpectrumProcessor:
    """Convert raw USB byte buffers into averaged dBFS spectra."""

    def __init__(self, cfg: SpectrumConfig) -> None:
        self.cfg = cfg
        self._lock = threading.Lock()
        self._avg: Optional[np.ndarray] = None
        self._buffer = bytearray()       # leftover bytes between calls
        self._latest_spectrum: Optional[np.ndarray] = None
        self._latest_freqs: Optional[np.ndarray] = None
        self._latest_eff_if: float = 0.0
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
            self._feed_count = getattr(self, '_feed_count', 0) + 1
            self._total_bytes = getattr(self, '_total_bytes', 0) + len(raw)

            self._buffer.extend(raw)
            cfg = self.cfg
            frame_bytes = cfg.fft_size * 2  # always 16-bit real samples

            while len(self._buffer) >= frame_bytes:
                chunk = bytes(self._buffer[:frame_bytes])
                del self._buffer[:frame_bytes]
                self._process_frame(chunk)

    def debug_print(self) -> None:
        cfg = self.cfg
        feed_count = getattr(self, '_feed_count', 0)
        total_bytes = getattr(self, '_total_bytes', 0)
        print("=" * 60)
        print(f"[DSP CONFIG]")
        print(f"  sample_rate : {cfg.sample_rate/1e6:.2f} MHz")
        print(f"  center_freq : {cfg.center_freq/1e6:.4f} MHz")
        print(f"  if_freq     : {cfg.if_freq/1e6:.4f} MHz  (efetivo: {self._latest_eff_if/1e6:.4f} MHz)")
        print(f"  fft_size    : {cfg.fft_size}")
        print(f"  window      : {cfg.window}")
        print(f"  averages    : {cfg.averages}")
        print(f"[STREAM]")
        print(f"  feed() calls: {feed_count}")
        print(f"  total bytes : {total_bytes:,}")
        print(f"  buffer left : {len(self._buffer)} bytes")
        if self._latest_freqs is not None and self._latest_spectrum is not None:
            f = self._latest_freqs
            p = self._latest_spectrum
            raw_f = getattr(self, '_latest_raw_freqs', f)
            # Exclude DC bin (0) and last 10% of bins (Nyquist artifact region)
            nyq_cut = max(5, cfg.fft_size // 20)
            p_trim = p[1:-nyq_cut]
            f_trim = f[1:-nyq_cut]
            raw_trim = raw_f[1:-nyq_cut]
            peak_idx = int(np.argmax(p_trim))
            print(f"[SPECTRUM RF axis]")
            print(f"  freq range  : {f[0]/1e6:.3f} – {f[-1]/1e6:.3f} MHz")
            print(f"  peak power  : {p_trim[peak_idx]:.1f} dBFS  @  {f_trim[peak_idx]/1e6:.4f} MHz  (ADC: {raw_trim[peak_idx]/1e6:.4f} MHz)")
            print(f"  noise floor : {np.percentile(p_trim, 10):.1f} dBFS")
            print(f"[TOP 5 PEAKS em frequência ADC bruta]")
            top5 = np.argsort(p_trim)[-5:][::-1]
            for i in top5:
                print(f"  {p_trim[i]:6.1f} dBFS  ADC={raw_trim[i]/1e6:.4f} MHz  RF={f_trim[i]/1e6:.4f} MHz")
        else:
            print("[SPECTRUM] no data yet")
        print("=" * 60)

    def _process_frame(self, chunk: bytes) -> None:
        cfg = self.cfg
        arr = np.frombuffer(chunk, dtype=np.int16).astype(np.float32)
        arr -= arr.mean()  # remove ADC DC offset / LO leakage
        arr /= self._fs
        win = _window(cfg.window, cfg.fft_size)
        spec = np.fft.rfft(arr * win)
        # Raw ADC frequencies 0..fs/2
        raw_freqs = np.fft.rfftfreq(cfg.fft_size, d=1.0 / cfg.sample_rate)
        # Effective IF: fold into [0, Nyquist] to handle aliasing when
        # if_freq > sample_rate/2 (e.g. IF=4.57 MHz with ADC at 8 MS/s → 3.43 MHz)
        nyq = cfg.sample_rate / 2.0
        f = cfg.if_freq % cfg.sample_rate
        eff_if = cfg.sample_rate - f if f > nyq else f
        freqs = raw_freqs - eff_if + cfg.center_freq
        self._latest_raw_freqs = raw_freqs
        self._latest_eff_if = eff_if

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

    def effective_if_hz(self) -> float:
        """Effective IF after aliasing fold — use this for x_range calculations."""
        return self._latest_eff_if

    # --------------------------------------------------------- read-out
    def latest(self) -> tuple[Optional[np.ndarray], Optional[np.ndarray]]:
        """Return (frequencies_hz, power_db) of the last computed spectrum."""
        with self._lock:
            if self._latest_spectrum is None:
                return None, None
            return self._latest_freqs, self._latest_spectrum
