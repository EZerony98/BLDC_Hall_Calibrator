"""真实 PLC 工位的轮询、测角和分度闭环。"""

from pathlib import Path
from threading import Event, Lock

from PySide6.QtCore import QThread, Signal

from drivers.labjack_t7_driver import LabJackT7Driver
from drivers.plc_fins import FinsPlcDriver
from models.calibration import MotorRecipe, PlcSnapshot
from services.acquisition_service import analyze_reading
from services.database import CalibrationDatabase
from services.springback import SpringbackCompensator
from services.test_service import CalibrationService


class StationCoordinatorWorker(QThread):
    snapshot_ready = Signal(object)
    reading_ready = Signal(object, list)
    cycle_finished = Signal(str, str, object, list)
    message_ready = Signal(str)

    def __init__(
        self, base_dir: Path, settings: dict, recipe: MotorRecipe,
        db: CalibrationDatabase, parent=None,
    ) -> None:
        super().__init__(parent)
        self.labjack_cfg = settings["labjack"]
        self.plc_cfg = settings["omron_plc"]
        self.plc = FinsPlcDriver(self.plc_cfg)
        self._job_lock = Lock()
        self._stop = Event()
        self._recipe = recipe
        self._serial = ""
        self._generation = 0
        self._reading = None
        self._polarity = int(self.plc_cfg.get("adjust_dir_polarity", 1))
        self._compensator = SpringbackCompensator(recipe, polarity=self._polarity)
        self._calibration = CalibrationService(
            base_dir, db, self._compensator, self._report_measurement, self.message_ready.emit
        )

    def set_job(self, recipe: MotorRecipe, serial: str) -> None:
        with self._job_lock:
            self._recipe, self._serial = recipe, serial
            self._generation += 1

    def _job(self):
        with self._job_lock:
            return self._recipe, self._serial, self._generation

    def stop(self) -> None:
        self._stop.set()

    def _report_measurement(self, _frame, _result, steps) -> None:
        self.reading_ready.emit(self._reading, steps)

    def run(self) -> None:
        if not self.plc_cfg.get("enabled", False):
            return

        handled_iteration = None
        active_generation = -1
        wait_for_start = True
        initial_angle = None
        while not self._stop.is_set():
            recipe, sn, generation = self._job()
            if generation != active_generation:
                self._compensator.reset(recipe, polarity=self._polarity)
                active_generation = generation
                handled_iteration = None
                initial_angle = None
                wait_for_start = True

            try:
                snap = self.plc.read_snapshot()
                self.snapshot_ready.emit(snap)
                if self._stop.is_set() or self._job()[2] != generation:
                    continue
                self.plc.send_heartbeat_and_recipe(bool(sn), recipe)
                if snap.step_state in (0, 10, 20):
                    wait_for_start = False
                should_measure = (
                    sn and snap.scan_unlocked and not wait_for_start and snap.step_state == 30
                    and snap.iter_count != handled_iteration
                )
                if should_measure:
                    handled_iteration = snap.iter_count
                    daq = LabJackT7Driver(self.labjack_cfg)
                    try:
                        daq.start_stream(recipe)
                        frame = daq.read_frame()
                    finally:
                        daq.disconnect()
                    if self._stop.is_set() or self._job()[2] != generation:
                        continue
                    frame.serial_number = sn
                    self._reading = analyze_reading(frame, recipe, self.labjack_cfg, details=True)
                    res = self._reading.result
                    if res is None:
                        self._report_measurement(frame, None, list(self._compensator.history))
                        self.plc.send_decision(3, 0.0)
                        self.set_job(recipe, "")
                        self.message_ready.emit(self._reading.analysis_note)
                        self.cycle_finished.emit("NG", self._reading.analysis_note, None, [])
                        continue
                    if initial_angle is None and res.angle_valid:
                        initial_angle = res.park_angle_deg

                    def send_if_current(decision_code, mechanical_angle):
                        if self._stop.is_set() or self._job()[2] != generation:
                            raise RuntimeError("工位已停止或 SN 已变更")
                        self.plc.send_decision(decision_code, mechanical_angle)

                    completed = self._calibration.evaluate_iteration(
                        snap, frame, res, recipe, sn, initial_angle, send_if_current,
                    )
                    if completed is not None:
                        status, message, steps = completed
                        self.set_job(recipe, "")
                        self.cycle_finished.emit(status, message, res, steps)
            except Exception as error:
                if not self.plc.is_connected:
                    self.snapshot_ready.emit(PlcSnapshot())
                self.message_ready.emit(str(error))
                self._stop.wait(0.25)
            self._stop.wait(0.06)

        if self.plc.is_connected:
            try:
                recipe, _, _ = self._job()
                self.plc.send_heartbeat_and_recipe(False, recipe)
            except Exception as error:
                self.message_ready.emit(str(error))
        self.plc.disconnect()
