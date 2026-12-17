"""闭环测角判定及 PLC 确认后的过站记录。"""

from copy import deepcopy
from dataclasses import dataclass
from enum import IntEnum
from pathlib import Path
from typing import Optional

from models.acquisition import AcquisitionReading
from models.calibration import DspResult, IterationStep, PlcSnapshot
from services.database import CalibrationDatabase
from services.springback import DirectionReversedAlarm, SpringbackCompensator
from services.waveform_io import save_waveform_npz


class MeasureDecision(IntEnum):
    ADJUST = 1
    PASS = 2
    NG = 3


@dataclass
class CalibrationDecision:
    code: MeasureDecision
    message: str
    num_adjustments: int
    reading: Optional[AcquisitionReading]
    compensator: SpringbackCompensator
    initial_angle: Optional[float]
    adjust_mech_deg: float = 0.0

    @property
    def result(self) -> Optional[DspResult]:
        return self.reading.result if self.reading is not None else None


class CalibrationService:
    def __init__(self, base_dir: Path, db: CalibrationDatabase) -> None:
        self.base_dir = base_dir
        self.db = db

    def evaluate_iteration(
        self, snap: PlcSnapshot, reading: Optional[AcquisitionReading],
        compensator: SpringbackCompensator, initial_angle: Optional[float],
        capture_error: str = "",
    ) -> CalibrationDecision:
        # 只有 PLC 确认序号后才采用本轮更新的回弹学习结果。
        trial = deepcopy(compensator)
        result = reading.result if reading is not None else None
        decision = CalibrationDecision(MeasureDecision.NG, "", snap.iter_count, reading, trial, initial_angle)
        if result is None:
            note = reading.analysis_note if reading is not None else ""
            decision.message = capture_error or note or "T7 未得到有效测角结果"
            return decision

        if result.angle_valid and decision.initial_angle is None:
            decision.initial_angle = result.park_angle_deg
        if not result.incoming_ok:
            if result.angle_valid:
                trial.history.append(IterationStep(snap.iter_count, result.park_angle_deg, result.delta_elec_deg, 0.0))
            decision.message = "，".join(result.ng_reasons) or "来料参数超限"
            return decision

        try:
            step = trial.compute_next_mech_step(snap.iter_count, result.park_angle_deg, result.delta_elec_deg)
        except DirectionReversedAlarm as error:
            decision.message = str(error)
            return decision

        if result.is_pass:
            decision.code = MeasureDecision.PASS
            decision.message = f"第 {snap.iter_count} 次复测命中合格区 ({result.park_angle_deg:+.2f}°)"
        elif snap.iter_count >= trial.recipe.max_adjust_iterations:
            trial.history[-1].cmd_mech_deg = 0.0
            decision.message = f"达到最大调角次数，残余电角 {result.delta_elec_deg:+.2f}°"
        else:
            decision.code = MeasureDecision.ADJUST
            decision.adjust_mech_deg = step
            decision.message = f"第 {snap.iter_count + 1} 次分度修调 · 机械角 {step:+.2f}°"
        return decision

    def record_cycle(self, serial: str, decision: CalibrationDecision) -> None:
        waveform_path = ""
        if decision.code == MeasureDecision.NG and decision.reading is not None:
            waveform_path = str(save_waveform_npz(decision.reading.frame, self.base_dir, serial, prefix="NG_PLC"))
        self.db.save_production_run(
            serial, decision.compensator.recipe, decision.initial_angle, decision.result,
            decision.compensator.history, decision.code.name,
            ng_reason=decision.message if decision.code == MeasureDecision.NG else "",
            waveform_path=waveform_path, iteration_count=decision.num_adjustments,
        )
