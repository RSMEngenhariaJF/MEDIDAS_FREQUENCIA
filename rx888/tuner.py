"""R820T2 tuner control through the SDDC firmware.

The actual R820T2 register sequencing is implemented inside SDDC_FX3.img;
from the host side we only need to send TUNERINIT once, then TUNERTUNE
with the desired LO frequency in Hz, plus SETARGFX3 for gain/bandwidth.
"""
from __future__ import annotations

import logging
import struct

from .constants import ArgID, FX3Cmd  # ArgID used by set_bandwidth/set_gain_index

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
        ref_freq = struct.pack("<I", 32_000_000)  # R820T2 reference: 32 MHz
        self.device.vendor_out(FX3Cmd.R82XXINIT, 0, 0, ref_freq)
        self._initialised = True

    def standby(self) -> None:
        if self._initialised:
            self.device.vendor_out(FX3Cmd.R82XXSTDBY)
            self._initialised = False

    def tune(self, lo_hz: int) -> None:
        if not self._initialised:
            self.initialise()
        payload = struct.pack("<Q", int(lo_hz))
        self.device.vendor_out(FX3Cmd.R82XXTUNE, 0, 0, payload)
        self._lo_hz = int(lo_hz)

    def lo_hz(self) -> int:
        return self._lo_hz

    def set_bandwidth(self, hz: int) -> None:
        bw = min(R820T2_BANDWIDTHS_HZ, key=lambda x: abs(x - hz))
        try:
            self.device.set_arg(ArgID.TUNER_BW, bw)
        except Exception as e:
            log.debug("set_bandwidth ignored: %s", e)
        self._bw_hz = bw

    def bandwidth_hz(self) -> int:
        return self._bw_hz

    def set_gain_index(self, idx: int) -> None:
        idx = max(0, min(15, int(idx)))
        try:
            self.device.set_arg(ArgID.TUNER_GAIN, idx)
        except Exception as e:
            log.debug("set_gain_index ignored: %s", e)
        self._gain_idx = idx

    def gain_index(self) -> int:
        return self._gain_idx
