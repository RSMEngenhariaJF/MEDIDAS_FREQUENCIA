"""R820T2 tuner control through the SDDC firmware.

The actual R820T2 register sequencing is implemented inside SDDC_FX3.img;
from the host side we only need to send TUNERINIT once, then TUNERTUNE
with the desired LO frequency in Hz, plus SETARGFX3 for gain/bandwidth.
"""
from __future__ import annotations

import logging
import struct

from .constants import ArgID, FX3Cmd

log = logging.getLogger(__name__)

# Reasonable bandwidth steps (Hz) the firmware will round to nearest filter
R820T2_BANDWIDTHS_HZ = (
    350_000, 450_000, 600_000, 1_000_000, 1_200_000, 1_500_000,
    1_800_000, 2_200_000, 3_000_000, 5_000_000, 8_000_000,
)


class R820T2Controller:
    def __init__(self, device) -> None:
        self.device = device
        self._initialised = False
        self._lo_hz = 0
        self._bw_hz = 1_500_000
        self._gain_idx = 8

    def initialise(self) -> None:
        """Power up the tuner.  Must be called before any tune()."""
        log.info("Initialising R820T2 tuner")
        self.device.vendor_out(FX3Cmd.TUNERINIT)
        self._initialised = True

    def standby(self) -> None:
        if self._initialised:
            self.device.vendor_out(FX3Cmd.TUNERSTDBY)
            self._initialised = False

    def tune(self, lo_hz: int) -> None:
        if not self._initialised:
            self.initialise()
        # TUNERTUNE expects the LO frequency split across wValue/wIndex/data.
        # The SDDC firmware actually reads it from the data payload (u32 LE).
        payload = struct.pack("<I", int(lo_hz) & 0xFFFFFFFF)
        self.device.vendor_out(FX3Cmd.TUNERTUNE, 0, 0, payload)
        self._lo_hz = int(lo_hz)
        # Tell the firmware the same value via SETARGFX3 so internal state is
        # consistent with what the DDC expects (used by some firmware builds).
        self.device.set_arg(ArgID.TUNER_FREQ, int(lo_hz))

    def lo_hz(self) -> int:
        return self._lo_hz

    def set_bandwidth(self, hz: int) -> None:
        # Snap to the nearest supported value
        bw = min(R820T2_BANDWIDTHS_HZ, key=lambda x: abs(x - hz))
        self.device.set_arg(ArgID.TUNER_BW, bw)
        self._bw_hz = bw

    def bandwidth_hz(self) -> int:
        return self._bw_hz

    def set_gain_index(self, idx: int) -> None:
        idx = max(0, min(15, int(idx)))
        # The SDDC firmware accepts a single gain index that selects an
        # internal LNA + Mixer + VGA combination.
        self.device.set_arg(ArgID.TUNER_GAIN, idx)
        self._gain_idx = idx

    def gain_index(self) -> int:
        return self._gain_idx
