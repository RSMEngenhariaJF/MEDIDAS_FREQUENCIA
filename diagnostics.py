"""USB diagnostic for the RX-888.

Run this if "Conectar" não funciona. Ele varre o barramento USB e mostra
exatamente em que estado o dispositivo está (bootloader vs firmware
carregado), VID/PID detectado, e se o backend libusb está funcional.

    python diagnostics.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import usb.core
import usb.util

from rx888.constants import (
    FX3_BOOTLOADER_PIDS, FX3_BOOTLOADER_VID, RX888_PIDS, RX888_VID,
)


def check_backend() -> bool:
    try:
        backend = usb.backend.libusb1.get_backend()
    except Exception as e:
        print(f"[ERRO] libusb1 não pôde ser carregado: {e}")
        print("       Instale: pip install libusb-package")
        return False
    if backend is None:
        print("[ERRO] Nenhum backend libusb disponível.")
        print("       Tente: pip install libusb-package")
        return False
    print("[OK] Backend libusb1 disponível.")
    return True


def enumerate_all() -> None:
    print("\n--- Dispositivos USB visíveis ---")
    found = False
    for d in usb.core.find(find_all=True):
        try:
            mfg = usb.util.get_string(d, d.iManufacturer) if d.iManufacturer else ""
            prod = usb.util.get_string(d, d.iProduct) if d.iProduct else ""
        except Exception:
            mfg = prod = ""
        marker = ""
        if d.idVendor == FX3_BOOTLOADER_VID and d.idProduct in FX3_BOOTLOADER_PIDS:
            marker = "  <-- FX3 EM BOOTLOADER (precisa de firmware)"
        if d.idVendor == RX888_VID and d.idProduct in RX888_PIDS:
            marker = "  <-- RX-888 PRONTO PARA USO"
        print(f"  VID=0x{d.idVendor:04X} PID=0x{d.idProduct:04X}"
              f"  bus={d.bus} addr={d.address}  {mfg} {prod}{marker}")
        found = True
    if not found:
        print("  (nenhum dispositivo USB encontrado — driver libusb pode estar bloqueado)")


def check_rx888() -> int:
    print("\n--- Procurando RX-888 ---")
    for pid in RX888_PIDS:
        d = usb.core.find(idVendor=RX888_VID, idProduct=pid)
        if d is not None:
            print(f"[OK] RX-888 com firmware carregado encontrado "
                  f"(VID=0x{RX888_VID:04X} PID=0x{pid:04X}).")
            return 0

    for pid in FX3_BOOTLOADER_PIDS:
        d = usb.core.find(idVendor=FX3_BOOTLOADER_VID, idProduct=pid)
        if d is not None:
            print(f"[INFO] FX3 em bootloader (VID=0x{FX3_BOOTLOADER_VID:04X} "
                  f"PID=0x{pid:04X}).")
            fw = Path(__file__).resolve().parent / "firmware" / "SDDC_FX3.img"
            if fw.exists():
                print(f"[OK] Firmware encontrado em {fw} — pronto para upload.")
            else:
                print(f"[FALTA] Coloque o arquivo SDDC_FX3.img em {fw}.")
                print("        Veja firmware/README.md para instruções.")
            return 0
    print("[ERRO] Nenhum RX-888 nem FX3 encontrado. Verifique:")
    print("       1) Cabo USB3 (azul) e porta USB3.")
    print("       2) Driver WinUSB instalado via Zadig na interface FX3.")
    print("       3) Energia externa, se for um modelo que requer fonte.")
    return 1


def main() -> int:
    if not check_backend():
        return 1
    enumerate_all()
    return check_rx888()


if __name__ == "__main__":
    sys.exit(main())
