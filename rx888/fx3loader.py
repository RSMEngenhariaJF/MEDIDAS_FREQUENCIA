"""Cypress FX3 RAM firmware loader.

Implements the .img boot-image format documented in Cypress AN76405 so we
can upload SDDC_FX3.img into the FX3 RAM via vendor request 0xA0. After a
successful upload the FX3 re-enumerates with the SDDC VID/PID.
"""
from __future__ import annotations

import struct
import time
from pathlib import Path

import libusb_package
import usb.core
import usb.util

_BACKEND = libusb_package.get_libusb1_backend()

VENDOR_REQ_FW_LOAD = 0xA0
MAX_WRITE_SIZE = 4096  # bytes per control transfer


class FX3LoadError(RuntimeError):
    pass


def _ctrl_write(dev: usb.core.Device, address: int, data: bytes) -> None:
    """Write a chunk of firmware to FX3 RAM using vendor request 0xA0."""
    bm_request_type = 0x40  # vendor, host -> device
    written = 0
    view = memoryview(data)
    while written < len(view):
        chunk = bytes(view[written:written + MAX_WRITE_SIZE])
        addr = address + written
        w_value = addr & 0xFFFF
        w_index = (addr >> 16) & 0xFFFF
        n = dev.ctrl_transfer(bm_request_type, VENDOR_REQ_FW_LOAD,
                              w_value, w_index, chunk, timeout=2000)
        if n != len(chunk):
            raise FX3LoadError(f"Short write at 0x{addr:08X}: {n}/{len(chunk)}")
        written += len(chunk)


def parse_fx3_image(path: str | Path) -> tuple[list[tuple[int, bytes]], int]:
    """Parse a Cypress FX3 .img and return (sections, entry_point).

    Image layout:
        [0..1]   magic 'C' 'Y'
        [2]      image control flags
        [3]      image type (0xB0 = FX3 normal FW)
        Then repeated:
            dwLength  (u32, in DWORDs; 0 marks end-of-data)
            dwAddress (u32)
            data       (dwLength * 4 bytes)
        Final entry has dwLength = 0; dwAddress = entry point.
        Followed by a 4-byte checksum (ignored by the loader).
    """
    raw = Path(path).read_bytes()
    if len(raw) < 8 or raw[0] != 0x43 or raw[1] != 0x59:
        raise FX3LoadError(f"{path}: not a Cypress FX3 image (bad magic)")

    sections: list[tuple[int, bytes]] = []
    pos = 4
    while pos + 8 <= len(raw):
        dw_len, dw_addr = struct.unpack_from("<II", raw, pos)
        pos += 8
        if dw_len == 0:
            return sections, dw_addr  # entry point
        nbytes = dw_len * 4
        if pos + nbytes > len(raw):
            raise FX3LoadError("Truncated FX3 image")
        sections.append((dw_addr, raw[pos:pos + nbytes]))
        pos += nbytes
    raise FX3LoadError("FX3 image missing end-of-data marker")


def load_fx3_firmware(dev: usb.core.Device, image_path: str | Path,
                       progress=None) -> int:
    """Upload firmware to a FX3 in bootloader state. Returns entry point."""
    sections, entry_point = parse_fx3_image(image_path)
    total = sum(len(d) for _, d in sections)
    written = 0
    for addr, data in sections:
        _ctrl_write(dev, addr, data)
        written += len(data)
        if progress:
            progress(written, total)
    # Trigger execution: vendor 0xA0 to entry_point with zero-length data
    bm = 0x40
    dev.ctrl_transfer(bm, VENDOR_REQ_FW_LOAD,
                      entry_point & 0xFFFF, (entry_point >> 16) & 0xFFFF,
                      b"", timeout=2000)
    return entry_point


def wait_for_renumeration(vid: int, pids: tuple[int, ...],
                          timeout: float = 8.0) -> usb.core.Device | None:
    """Poll until a device with the given VID/PID(s) appears."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        for pid in pids:
            d = usb.core.find(idVendor=vid, idProduct=pid, backend=_BACKEND)
            if d is not None:
                return d
        time.sleep(0.2)
    return None
