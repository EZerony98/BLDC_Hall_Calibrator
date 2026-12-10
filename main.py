#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
BLDC 电机霍尔磁钢实测采集 (PySide6 + LabJack T7)
启动入口:
  .venv\\Scripts\\python.exe main.py
"""

from pathlib import Path
import sys

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from ui.main_window import MainCalibratorWindow


def main() -> int:
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName("BLDC_Hall_Calibrator")

    base_dir = Path(__file__).resolve().parent
    win = MainCalibratorWindow(base_dir=base_dir)
    win.show()
    try:
        return app.exec()
    finally:
        win.wait_for_io()


if __name__ == "__main__":
    sys.exit(main())
