"""Entry point for the RX-888 spectrum analyzer GUI.

Usage:
    python main.py                       # uses firmware/SDDC_FX3.img
    python main.py --firmware path.img   # custom firmware location
"""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from PyQt5 import QtWidgets

from ui.main_window import MainWindow


def main() -> int:
    parser = argparse.ArgumentParser(description="RX-888 Spectrum Analyzer")
    parser.add_argument("--firmware", type=Path, default=None,
                        help="Path to SDDC_FX3.img (default: firmware/SDDC_FX3.img)")
    parser.add_argument("--log-level", default="INFO",
                        help="Logging level (DEBUG, INFO, WARNING, ERROR)")
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level.upper(), logging.INFO),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )

    app = QtWidgets.QApplication(sys.argv)
    app.setStyle("Fusion")
    win = MainWindow(firmware_path=args.firmware)
    win.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
