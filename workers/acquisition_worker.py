"""LabJack T7 会话及波形保存任务。"""

import time
from pathlib import Path
from threading import Event

from PySide6.QtCore import QThread, Signal

from drivers.labjack_t7_driver import LabJackT7Driver
from models.calibration import DspResult, MotorRecipe, WaveformFrame
from services.acquisition_service import analyze_bidirectional_files, analyze_reading
from services.database import CalibrationDatabase
from services.waveform_io import save_waveform_npz, write_waveform_npz


class AcquisitionWorker(QThread):
    stream_opened = Signal(str)
    reading_ready = Signal(object)
    failed = Signal(str)

    def __init__(self, config: dict, recipe: MotorRecipe, parent=None, *, single_frame: bool = False) -> None:
        super().__init__(parent)
        self.config = config
        self.recipe = recipe
        self.single_frame = single_frame
        self._stop = Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        driver = None
        failure = ""
        try:
            if self._stop.is_set():
                return
            driver = LabJackT7Driver(self.config)
            driver.start_stream(self.recipe)
            self.stream_opened.emit(driver.device_info_str)

            next_update = 0.0
            while not self._stop.is_set():
                frame = driver.read_frame()
                if self._stop.is_set():
                    break
                now = time.monotonic()
                if now >= next_update:
                    self.reading_ready.emit(analyze_reading(frame, self.recipe, self.config, details=True))
                    if self.single_frame:
                        break
                    next_update = now + 0.12
        except Exception as error:
            if not self._stop.is_set():
                failure = f"T7 采集失败 · {error}"
        finally:
            if driver is not None:
                try:
                    driver.disconnect()
                except Exception as error:
                    if not failure:
                        failure = f"T7 释放连接时出错 · {error}"
            if failure:
                self.failed.emit(failure)


class WaveformSaveWorker(QThread):
    saved = Signal(str)
    failed = Signal(str)

    def __init__(self, frame: WaveformFrame, path: Path, model_code: str, parent=None) -> None:
        super().__init__(parent)
        self.frame = frame
        self.path = path
        self.model_code = model_code

    def run(self) -> None:
        try:
            write_waveform_npz(self.frame, self.path, self.model_code)
        except Exception as error:
            self.failed.emit(f"保存波形失败 · {error}")
        else:
            self.saved.emit(str(self.path))


class BidirectionalAnalysisWorker(QThread):
    analyzed = Signal(object)
    failed = Signal(str)

    def __init__(self, cw_path: Path, ccw_path: Path, recipe: MotorRecipe, config: dict, parent=None) -> None:
        super().__init__(parent)
        self.cw_path = cw_path
        self.ccw_path = ccw_path
        self.recipe = recipe
        self.config = config

    def run(self) -> None:
        try:
            result = analyze_bidirectional_files(self.cw_path, self.ccw_path, self.recipe, self.config)
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.analyzed.emit(result)


class ManualRecordWorker(QThread):
    saved = Signal(str, str, object)
    failed = Signal(str)

    def __init__(
        self,
        db: CalibrationDatabase,
        base_dir: Path,
        serial_number: str,
        recipe: MotorRecipe,
        frame: WaveformFrame,
        result: DspResult,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.db = db
        self.base_dir = base_dir
        self.serial_number = serial_number
        self.recipe = recipe
        self.frame = frame
        self.result = result

    def run(self) -> None:
        result, sn = self.result, self.serial_number
        status = "PASS" if result.is_pass else "NG"
        reasons = ["电角度偏差超出配方公差"] if not result.is_pass and result.incoming_ok else []
        reasons.extend(result.ng_reasons)
        reason = "，".join(reasons)
        try:
            waveform_path = ""
            if not result.is_pass:
                waveform_path = str(save_waveform_npz(self.frame, self.base_dir, sn, prefix="NG_MANUAL"))
            self.db.save_production_run(
                sn, self.recipe, result.park_angle_deg if result.angle_valid else None,
                result, [], status,
                ng_reason="" if result.is_pass else reason,
                waveform_path=waveform_path, source_kind="T7",
            )
        except Exception as error:
            self.failed.emit(f"保存 SN {sn} 的检测记录失败 · {error}")
        else:
            self.saved.emit(status, f"已记录 SN {sn}", result)
