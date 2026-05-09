"""Wideband FM demodulator for the RX-888 ADC stream.

Performance-critical design decisions:
  - NCO uses np.cumprod (complex64) instead of np.exp — ~15x faster
  - Effective IF accounts for aliasing when if_freq > sample_rate/2
  - USB thread only enqueues bytes (non-blocking); DSP runs in a dedicated thread
  - Squelch gates audio when IF signal power is below threshold

Chain:
  1. Effective IF aliasing correction (for low ADC rates)
  2. cumprod NCO mix to complex baseband
  3. LP FIR (127 taps) + integer decimate to ~320-400 kHz
  4. Squelch: measure IF power, mute if below threshold
  5. FM discriminator: angle(x[n] × conj(x[n-1]))
  6. Audio LP FIR at configurable cutoff (default 15 kHz)
  7. Polyphase resample to 48 kHz
  8. De-emphasis 1-pole IIR
  9. Volume + soft clip → sounddevice write
"""
from __future__ import annotations

import logging
import queue
import threading
from math import gcd

import numpy as np
from scipy.signal import firwin, lfilter, lfilter_zi, resample_poly

log = logging.getLogger(__name__)

AUDIO_RATE   = 48_000
FM_DEVIATION = 75_000     # Hz
AUDIO_BW     = 15_000     # Hz
DEEMPH_75US  = 75e-6
DEEMPH_50US  = 50e-6

_CANDIDATES = (320_000, 400_000, 480_000, 240_000, 192_000)


def _pick_decimation(sr: float):
    best = None
    best_cost = float("inf")
    for target in _CANDIDATES:
        dec = max(1, round(sr / target))
        rate1 = sr / dec
        g = gcd(round(rate1), AUDIO_RATE)
        up = AUDIO_RATE // g
        dn = round(rate1) // g
        cost = dn + (1000 if rate1 < 200_000 else 0)
        if cost < best_cost:
            best_cost = cost
            best = (dec, rate1, up, dn)
    return best


def _effective_if(if_hz: float, sr: float) -> float:
    """Alias if_hz into [0, sr/2] — handles ADC rates where IF > Nyquist."""
    nyq = sr / 2.0
    f = if_hz % sr
    return sr - f if f > nyq else f


def _deemph_coeffs(tc: float):
    a = float(np.exp(-1.0 / (AUDIO_RATE * tc)))
    b = np.array([1.0 - a], dtype=np.float32)
    ac = np.array([1.0, -a], dtype=np.float32)
    return b, ac, lfilter_zi(b, ac).astype(np.float32)


def _nco(n: int, if_hz: float, sr: float, phase_samples: int) -> np.ndarray:
    """
    Fast NCO via cumprod of complex64 rotations.
    ~15x faster than np.exp on float64 for large n.
    """
    dphi = -2.0 * np.pi * if_hz / sr
    rot = np.complex64(np.exp(1j * dphi))
    phase0 = np.complex64(np.exp(1j * dphi * (phase_samples % round(sr))))
    # cumprod([rot]*n) = [rot^1, rot^2, ..., rot^n]
    # divide by rot → [rot^0, rot^1, ..., rot^(n-1)]
    nco_vec = np.cumprod(np.full(n, rot, dtype=np.complex64)) / rot
    return nco_vec * phase0


class FMDemodulator:
    def __init__(self, sample_rate: float = 64e6, if_freq: float = 4.57e6,
                 deemph_tc: float = DEEMPH_75US,
                 fm_deviation: float = FM_DEVIATION,
                 audio_bw: float = AUDIO_BW,
                 squelch_db: float = -70.0) -> None:
        try:
            import sounddevice as _sd
            self._sd = _sd
        except ImportError:
            self._sd = None
            log.warning("sounddevice não instalado — FM áudio desativado")

        self._sr        = float(sample_rate)
        self._if        = float(if_freq)
        self._deemph_tc = float(deemph_tc)
        self._fm_dev    = float(fm_deviation)
        self._audio_bw  = float(audio_bw)
        self._squelch   = 10.0 ** (float(squelch_db) / 10.0)  # linear power
        self._volume    = 1.0

        self._active = False
        self._stream = None
        self._thread: threading.Thread | None = None
        self._queue: queue.Queue[bytes | None] = queue.Queue(maxsize=128)
        self._cfg_lock = threading.Lock()
        self._rebuild_needed = threading.Event()

        self._phase_samples: int = 0
        self._prev_iq = np.complex64(1.0)
        self._squelch_power = 0.0   # exponential average of IF power

        self._fir1 = self._fir_audio = np.ones(1, dtype=np.float32)
        self._zi1_i = self._zi1_q = self._zi_audio = np.zeros(0, dtype=np.float32)
        self._deemph_b = self._deemph_a = np.ones(1, dtype=np.float32)
        self._deemph_zi = np.zeros(1, dtype=np.float32)
        self._dec1 = 1
        self._rate1 = self._sr
        self._poly_up = self._poly_dn = 1

        self._build_filters()

    # -------------------------------------------------------- filter design

    def _build_filters(self) -> None:
        sr   = self._sr
        ef   = _effective_if(self._if, sr)

        self._dec1, self._rate1, self._poly_up, self._poly_dn = \
            _pick_decimation(sr)

        cutoff1 = min(100_000.0, self._rate1 * 0.45) / (sr / 2.0)
        fir1    = firwin(127, cutoff1).astype(np.float32)
        zi1     = lfilter_zi(fir1, [1.0]).astype(np.float32)

        cutoff_a  = min(self._audio_bw, self._rate1 * 0.45) / (self._rate1 / 2.0)
        fir_audio = firwin(127, cutoff_a).astype(np.float32)
        zi_audio  = lfilter_zi(fir_audio, [1.0]).astype(np.float32)

        deemph_b, deemph_a, deemph_zi = _deemph_coeffs(self._deemph_tc)

        with self._cfg_lock:
            self._effective_if_hz = ef
            self._fir1      = fir1
            self._zi1_i     = zi1.copy()
            self._zi1_q     = zi1.copy()
            self._fir_audio = fir_audio
            self._zi_audio  = zi_audio.copy()
            self._deemph_b  = deemph_b
            self._deemph_a  = deemph_a
            self._deemph_zi = deemph_zi.copy()

        self._phase_samples = 0
        self._prev_iq = np.complex64(1.0)
        self._squelch_power = 0.0

        log.debug("FM filters: sr=%.0f  eff_if=%.0f  dec=%d  rate1=%.0f  poly=%d/%d",
                  sr, ef, self._dec1, self._rate1, self._poly_up, self._poly_dn)

    # -------------------------------------------------------- public API

    def update_config(self, sample_rate: float | None = None,
                      if_freq: float | None = None,
                      deemph_tc: float | None = None,
                      fm_deviation: float | None = None,
                      audio_bw: float | None = None) -> None:
        mapping = [("_sr", sample_rate), ("_if", if_freq),
                   ("_deemph_tc", deemph_tc), ("_fm_dev", fm_deviation),
                   ("_audio_bw", audio_bw)]
        changed = any(
            v is not None and float(v) != getattr(self, a)
            for a, v in mapping
        )
        if not changed:
            return
        for attr, val in mapping:
            if val is not None:
                setattr(self, attr, float(val))
        if self._active:
            self._rebuild_needed.set()
        else:
            self._build_filters()

    def set_volume(self, v: float) -> None:
        self._volume = float(np.clip(v, 0.0, 2.0))

    def set_squelch_db(self, db: float) -> None:
        self._squelch = 10.0 ** (float(db) / 10.0)

    def start(self) -> None:
        if self._sd is None:
            log.warning("sounddevice indisponível")
            return
        if self._active:
            return
        try:
            self._stream = self._sd.OutputStream(
                samplerate=AUDIO_RATE, channels=1,
                dtype="float32", blocksize=0, latency="low")
            self._stream.start()
        except Exception as e:
            log.error("Falha ao abrir saída de áudio: %s", e)
            self._stream = None
            return

        # drain stale queue
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break

        self._build_filters()
        self._active = True
        self._thread = threading.Thread(
            target=self._audio_worker, daemon=True, name="fm-audio")
        self._thread.start()
        log.info("FM iniciado — eff_if=%.0f  dec=%d  rate1=%.0f  poly=%d/%d",
                 self._effective_if_hz, self._dec1,
                 self._rate1, self._poly_up, self._poly_dn)

    def stop(self) -> None:
        if not self._active:
            return
        self._active = False
        # Drain the queue so the worker can see the sentinel
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        try:
            self._queue.put_nowait(None)
        except queue.Full:
            pass
        if self._thread:
            self._thread.join(timeout=2.0)
            self._thread = None
        if self._stream is not None:
            try:
                self._stream.stop()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

    def is_active(self) -> bool:
        return self._active

    def feed(self, raw: bytes) -> None:
        if not self._active:
            return
        try:
            self._queue.put_nowait(raw)
        except queue.Full:
            pass  # drop frame; never block USB thread

    # -------------------------------------------------------- audio worker

    def _audio_worker(self) -> None:
        while self._active:
            if self._rebuild_needed.is_set():
                self._rebuild_needed.clear()
                self._build_filters()
            try:
                raw = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            if raw is None:
                break
            self._process(raw)

    # -------------------------------------------------------- DSP

    def _process(self, raw: bytes) -> None:
        samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
        samples /= 32768.0
        n = len(samples)

        # --- fast NCO via cumprod (complex64, ~15x faster than np.exp float64) ---
        with self._cfg_lock:
            ef = self._effective_if_hz

        nco = _nco(n, ef, self._sr, self._phase_samples)
        self._phase_samples = (self._phase_samples + n) % round(self._sr)
        iq = (samples * nco).astype(np.complex64)

        with self._cfg_lock:
            fir1      = self._fir1
            fir_audio = self._fir_audio
            deemph_b  = self._deemph_b
            deemph_a  = self._deemph_a

            # Stage-1: LP filter + decimate
            ri, self._zi1_i = lfilter(fir1, [1.0], iq.real, zi=self._zi1_i)
            rq, self._zi1_q = lfilter(fir1, [1.0], iq.imag, zi=self._zi1_q)
            bb = (ri[::self._dec1] + 1j * rq[::self._dec1]).astype(np.complex64)
            if len(bb) < 2:
                return

            # --- Squelch: measure IF power ---
            if_power = float(np.mean(np.abs(bb) ** 2))
            # Exponential average (~0.1s time constant)
            alpha_sq = min(1.0, len(bb) / (self._rate1 * 0.1))
            self._squelch_power += alpha_sq * (if_power - self._squelch_power)

            squelch_open = self._squelch_power >= self._squelch

            # FM discriminator
            prev = np.empty(len(bb), dtype=np.complex64)
            prev[0] = self._prev_iq
            prev[1:] = bb[:-1]
            self._prev_iq = bb[-1]
            demod = np.angle(bb * np.conj(prev)).astype(np.float32)
            demod *= float(self._rate1) / (2.0 * np.pi * self._fm_dev)

            # Audio LP
            demod, self._zi_audio = lfilter(
                fir_audio, [1.0], demod, zi=self._zi_audio)

            poly_up = self._poly_up
            poly_dn = self._poly_dn

            # Polyphase resample to 48 kHz
            audio = resample_poly(demod, poly_up, poly_dn,
                                  padtype="line").astype(np.float32) \
                if poly_up != poly_dn else demod

            # De-emphasis
            audio, self._deemph_zi = lfilter(
                deemph_b, deemph_a, audio, zi=self._deemph_zi)

        # Squelch gate
        if not squelch_open:
            audio = np.zeros_like(audio)

        audio = audio * self._volume
        np.clip(audio, -1.0, 1.0, out=audio)

        if self._stream is not None:
            try:
                self._stream.write(audio.reshape(-1, 1))
            except Exception as e:
                log.debug("Audio write: %s", e)
