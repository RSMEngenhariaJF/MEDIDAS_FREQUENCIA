"""High-level RX-888 device wrapper."""
from __future__ import annotations

import logging
import struct
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import usb.core
import usb.util

from .constants import (
    ADC_DEFAULT_RATE, BULK_IN_EP, FX3_BOOTLOADER_PIDS, FX3_BOOTLOADER_VID,
    FX3Cmd, GPIO, ArgID, RFMode, RX888_PIDS, RX888_VID,
)
from .fx3loader import load_fx3_firmware, wait_for_renumeration

log = logging.getLogger(__name__)


class RX888Error(RuntimeError):
    pass


class RX888Device:
    """Thin wrapper around the SDDC USB protocol of an RX-888.

    Typical usage:
        dev = RX888Device()
        dev.open(firmware_path="firmware/SDDC_FX3.img")
        dev.set_adc_rate(64_000_000)
        dev.set_mode(RFMode.HF)
        dev.start_stream(callback)
        ...
        dev.stop_stream()
        dev.close()
    """

    def __init__(self) -> None:
        self._dev: Optional[usb.core.Device] = None
        self._gpio_state: int = 0
        self._streaming: bool = False
        self._stream_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._adc_rate: int = ADC_DEFAULT_RATE
        self._mode: RFMode = RFMode.NOT_RUN

    # ------------------------------------------------------------------ open
    def open(self, firmware_path: str | Path | None = None) -> None:
        """Find the device, upload firmware if it is in bootloader mode,
        and claim the streaming interface."""
        # Already-running RX-888?
        dev = self._find_device(RX888_VID, RX888_PIDS)
        if dev is None:
            # Bootloader mode -> need firmware
            boot = self._find_device(FX3_BOOTLOADER_VID, FX3_BOOTLOADER_PIDS)
            if boot is None:
                raise RX888Error(
                    "RX-888 não encontrado. Verifique cabo USB3 e driver "
                    "(WinUSB via Zadig na interface FX3)."
                )
            if firmware_path is None:
                raise RX888Error(
                    "FX3 está em bootloader mas nenhum firmware foi indicado. "
                    "Forneça firmware/SDDC_FX3.img."
                )
            log.info("Uploading FX3 firmware: %s", firmware_path)
            load_fx3_firmware(boot, firmware_path)
            usb.util.dispose_resources(boot)
            time.sleep(0.5)
            dev = wait_for_renumeration(RX888_VID, RX888_PIDS, timeout=10.0)
            if dev is None:
                raise RX888Error(
                    "Firmware foi enviado mas o dispositivo não re-enumerou "
                    "como RX-888. Veja Gerenciador de Dispositivos / dmesg."
                )

        try:
            dev.set_configuration()
        except usb.core.USBError as e:
            # Configuration may already be active — ignore
            log.debug("set_configuration(): %s", e)

        cfg = dev.get_active_configuration()
        intf = cfg[(0, 0)]
        try:
            usb.util.claim_interface(dev, intf.bInterfaceNumber)
        except usb.core.USBError as e:
            raise RX888Error(f"Falha ao reivindicar interface USB: {e}") from e

        self._dev = dev
        log.info("RX-888 aberto (bus %s addr %s)", dev.bus, dev.address)

    def close(self) -> None:
        if self._streaming:
            self.stop_stream()
        if self._dev is not None:
            try:
                self.vendor_out(FX3Cmd.RESETFX3)
            except Exception:
                pass
            usb.util.dispose_resources(self._dev)
            self._dev = None

    @staticmethod
    def _find_device(vid: int, pids):
        for pid in pids:
            d = usb.core.find(idVendor=vid, idProduct=pid)
            if d is not None:
                return d
        return None

    # ---------------------------------------------------------- vendor IO
    def vendor_out(self, cmd: int, value: int = 0, index: int = 0,
                   data: bytes = b"") -> int:
        if self._dev is None:
            raise RX888Error("Dispositivo não está aberto")
        return self._dev.ctrl_transfer(0x40, int(cmd), value & 0xFFFF,
                                        index & 0xFFFF, data, timeout=1000)

    def vendor_in(self, cmd: int, length: int,
                  value: int = 0, index: int = 0) -> bytes:
        if self._dev is None:
            raise RX888Error("Dispositivo não está aberto")
        return bytes(self._dev.ctrl_transfer(0xC0, int(cmd), value & 0xFFFF,
                                              index & 0xFFFF, length,
                                              timeout=1000))

    # ---------------------------------------------------------- GPIO
    def set_gpio(self, mask: int, on: bool) -> None:
        if on:
            self._gpio_state |= mask
        else:
            self._gpio_state &= ~mask
        # GPIOFX3 takes the new state in wValue (low) / wIndex (high)
        self.vendor_out(FX3Cmd.GPIOFX3,
                        self._gpio_state & 0xFFFF,
                        (self._gpio_state >> 16) & 0xFFFF)

    def gpio_state(self) -> int:
        return self._gpio_state

    # ---------------------------------------------------------- params
    def set_arg(self, arg: ArgID, value: int) -> None:
        """Set an integer parameter. Value is sent as a 32-bit data payload."""
        payload = struct.pack("<I", value & 0xFFFFFFFF)
        self.vendor_out(FX3Cmd.SETARGFX3, int(arg), 0, payload)

    def set_adc_rate(self, hz: int) -> None:
        self._adc_rate = int(hz)
        self.set_arg(ArgID.ADC_FREQ, self._adc_rate)

    def adc_rate(self) -> int:
        return self._adc_rate

    # ---------------------------------------------------------- mode
    def set_mode(self, mode: RFMode) -> None:
        """Switch between HF (direct sampling) and VHF (R820T2 tuner)."""
        if mode == RFMode.HF:
            self.set_gpio(GPIO.VHF_EN, False)
            self.set_gpio(GPIO.PGA_EN, True)
        elif mode == RFMode.VHF:
            self.set_gpio(GPIO.VHF_EN, True)
            self.set_gpio(GPIO.PGA_EN, False)
        self._mode = mode

    def mode(self) -> RFMode:
        return self._mode

    # ---------------------------------------------------------- attenuator
    def set_hf_attenuator_db(self, db: int) -> None:
        """HF step attenuator: 0..31 dB in 1 dB steps (DAT-31 chip)."""
        db = max(0, min(31, int(db)))
        self.set_arg(ArgID.DAT31_ATT, db)

    def set_vhf_attenuator_db(self, db: int) -> None:
        db = max(0, min(31, int(db)))
        self.set_arg(ArgID.VHF_ATTENUATOR, db)

    # ---------------------------------------------------------- streaming
    def start_stream(self, callback: Callable[[bytes], None],
                     buffer_size: int = 262144) -> None:
        if self._streaming:
            return
        if self._dev is None:
            raise RX888Error("Dispositivo não está aberto")

        self.vendor_out(FX3Cmd.STARTFX3)

        self._stop_event.clear()
        self._streaming = True

        def _reader():
            ep = BULK_IN_EP
            while not self._stop_event.is_set():
                try:
                    data = self._dev.read(ep, buffer_size, timeout=1000)
                    if data:
                        callback(bytes(data))
                except usb.core.USBTimeoutError:
                    continue
                except usb.core.USBError as e:
                    log.warning("USB error during streaming: %s", e)
                    break

        self._stream_thread = threading.Thread(target=_reader,
                                                daemon=True,
                                                name="rx888-stream")
        self._stream_thread.start()

    def stop_stream(self) -> None:
        if not self._streaming:
            return
        self._stop_event.set()
        if self._stream_thread:
            self._stream_thread.join(timeout=2.0)
            self._stream_thread = None
        try:
            self.vendor_out(FX3Cmd.STOPFX3)
        except Exception as e:
            log.debug("STOPFX3 raised: %s", e)
        self._streaming = False

    def is_streaming(self) -> bool:
        return self._streaming
