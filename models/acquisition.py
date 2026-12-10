"""实时采集帧和测角结果。"""

from dataclasses import dataclass
from typing import Optional, Tuple

from models.calibration import DspResult, WaveformFrame


@dataclass(frozen=True)
class AcquisitionReading:
    frame: WaveformFrame
    bemf_vpp: Tuple[Optional[float], Optional[float], Optional[float]]
    result: Optional[DspResult] = None
    analysis_note: str = ""


@dataclass(frozen=True)
class BidirectionalMeasurement:
    cw: DspResult
    ccw: DspResult
    geometry_deg: float
    hysteresis_half_deg: float
