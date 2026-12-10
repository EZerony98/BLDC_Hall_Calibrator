"""单轮标定的判定、记录与分度指令。"""

from pathlib import Path
from typing import Callable, List, Optional, Tuple

from models.calibration import DspResult, IterationStep, MotorRecipe, PlcSnapshot, WaveformFrame
from services.database import CalibrationDatabase
from services.springback import DirectionReversedAlarm, SpringbackCompensator
from services.waveform_io import save_waveform_npz


class CalibrationService:
    def __init__(
        self,
        base_dir: Path,
        db: CalibrationDatabase,
        compensator: SpringbackCompensator,
        report_measurement: Callable[[WaveformFrame, DspResult, List[IterationStep]], None],
        report_status: Callable[[str], None],
    ) -> None:
        self.base_dir = base_dir
        self.db = db
        self.compensator = compensator
        self.report_measurement = report_measurement
        self.report_status = report_status

    def evaluate_iteration(
        self,
        snap: PlcSnapshot,
        frame: WaveformFrame,
        res: DspResult,
        recipe: MotorRecipe,
        barcode: str,
        initial_park_deg: Optional[float],
        send_decision: Callable[[int, float], None],
    ) -> Optional[Tuple[str, str, List[IterationStep]]]:
        # 来料不良直接拦截。
        if not res.incoming_ok:
            if res.angle_valid:
                step = IterationStep(snap.iter_count, res.park_angle_deg, res.delta_elec_deg, 0.0)
                self.compensator.history.append(step)
            steps_copy = list(self.compensator.history)
            self.report_measurement(frame, res, steps_copy)

            ng_msg = "; ".join(res.ng_reasons)
            wf_path = save_waveform_npz(frame, self.base_dir, barcode, prefix="NG_INCOMING")
            self.db.save_production_run(
                barcode, recipe, initial_park_deg, res, steps_copy, "NG",
                ng_reason=ng_msg, waveform_path=str(wf_path),
            )
            send_decision(3, 0.0)
            return "NG", f"来料异常拦截: {ng_msg}", steps_copy

        try:
            cmd_mech = self.compensator.compute_next_mech_step(
                snap.iter_count, res.park_angle_deg, res.delta_elec_deg
            )
        except DirectionReversedAlarm as alarm_err:
            steps_copy = list(self.compensator.history)
            self.report_measurement(frame, res, steps_copy)
            send_decision(3, 0.0)
            return "NG", str(alarm_err), steps_copy

        steps_copy = list(self.compensator.history)
        self.report_measurement(frame, res, steps_copy)

        if res.is_pass:
            self.db.save_production_run(barcode, recipe, initial_park_deg, res, steps_copy, "PASS")
            send_decision(2, 0.0)
            message = f"第 {snap.iter_count} 次复测命中合格区 ({res.park_angle_deg:+.2f}°)"
            return "PASS", message, steps_copy

        if snap.iter_count >= recipe.max_adjust_iterations:
            ng_msg = f"超最大修调次数 ({recipe.max_adjust_iterations} 次)，残余偏差 {res.delta_elec_deg:+.2f}°"
            wf_path = save_waveform_npz(frame, self.base_dir, barcode, prefix="NG_MAXITER")
            self.db.save_production_run(
                barcode, recipe, initial_park_deg, res, steps_copy, "NG",
                ng_reason=ng_msg, waveform_path=str(wf_path),
            )
            send_decision(3, 0.0)
            return "NG", ng_msg, steps_copy

        self.report_status(
            f"第 {snap.iter_count + 1}/{recipe.max_adjust_iterations} 次自动分度修调: "
            f"电角偏差 {res.delta_elec_deg:+.2f}° -> 下发轴机械转角 {cmd_mech:+.2f}°"
        )
        send_decision(1, cmd_mech)
        return None
