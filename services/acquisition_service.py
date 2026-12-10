"""整理实采帧。测角条件不足时仍返回原始波形。"""

from math import isfinite
from pathlib import Path
from typing import Optional

import numpy as np

from models.acquisition import AcquisitionReading, BidirectionalMeasurement
from models.calibration import DspResult, MotorRecipe, WaveformFrame
from services.clarke_park import analyze_frame, wrap_deg
from services.waveform_io import load_waveform_file


def _peak_to_peak(values: np.ndarray) -> Optional[float]:
    valid = values[np.isfinite(values)]
    return float(np.ptp(valid)) if len(valid) else None


def analyze_reading(
    frame: WaveformFrame, recipe: MotorRecipe, labjack_cfg: dict, details: bool = False
) -> AcquisitionReading:
    u, v, w = frame.u_a, frame.u_b, frame.u_c
    vpp = (_peak_to_peak(u), _peak_to_peak(v), _peak_to_peak(w))
    if frame.dropped_scans:
        return AcquisitionReading(frame, vpp, analysis_note="本帧有丢扫，角度暂不可用")

    phases_out_of_range = [
        phase for phase, values in zip("UVW", (u, v, w))
        if np.any(np.abs(values) >= recipe.ain_range_v)
    ]
    if phases_out_of_range:
        phase_names = "、".join(phases_out_of_range)
        return AcquisitionReading(
            frame, vpp, analysis_note=f"{phase_names} 相达到当前输入量程，角度暂不可用"
        )

    steady_hall = [
        phase for phase, values in zip("ABC", (frame.h_a, frame.h_b, frame.h_c))
        if np.ptp(values) == 0
    ]
    if steady_hall:
        phase_names = "、".join(steady_hall)
        return AcquisitionReading(frame, vpp, analysis_note=f"本帧霍尔 {phase_names} 未翻转")

    try:
        result = analyze_frame(frame, recipe, labjack_cfg, include_rd_details=details)
    except (ValueError, TypeError, IndexError, ArithmeticError) as error:
        return AcquisitionReading(frame, vpp, analysis_note=str(error))

    if not all(isfinite(value) for value in (
        result.park_angle_deg, result.delta_elec_deg, result.rpm_mech
    )):
        return AcquisitionReading(frame, vpp, analysis_note="本帧未得到有效角度")
    return AcquisitionReading(frame, vpp, result, "，".join(result.ng_reasons))


def combine_bidirectional_measurements(cw: DspResult, ccw: DspResult) -> BidirectionalMeasurement:
    half = wrap_deg(cw.park_angle_deg - ccw.park_angle_deg) / 2.0
    geometry = wrap_deg(ccw.park_angle_deg + half)
    return BidirectionalMeasurement(cw, ccw, geometry, half)


def analyze_bidirectional_files(
    cw_path: Path, ccw_path: Path, recipe: MotorRecipe, labjack_cfg: dict
) -> BidirectionalMeasurement:
    results = []
    for label, direction, path in (("CW", 1, cw_path), ("CCW", -1, ccw_path)):
        reading = analyze_reading(load_waveform_file(path), recipe, labjack_cfg)
        result = reading.result
        if result is None or not result.angle_valid:
            raise ValueError(f"{label} 文件 {path.name} 无法测角。{reading.analysis_note}")
        if result.direction != direction:
            raise ValueError(f"{path.name} 的实测转向和所选 {label} 不符，请核对两份文件的顺序。")
        results.append(result)
    return combine_bidirectional_measurements(*results)
