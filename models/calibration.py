# -*- coding: utf-8 -*-
"""全局核心数据模型定义"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Tuple
import numpy as np


class BemfAngleReference(str, Enum):
    INPUT_CHANNELS = "input_channels"
    NI_LINE_VOLTAGE = "ni_line_voltage"

    @property
    def label(self) -> str:
        return "NI 线电压" if self is BemfAngleReference.NI_LINE_VOLTAGE else "采集通道"


@dataclass
class MotorRecipe:
    """多机型工艺配方参数"""
    recipe_version: str = "1.0"
    model_code: str = "16MP2-24V"
    barcode_prefix: str = "16MP2"
    description: str = ""
    plc_recipe_id: int = 1
    pole_pairs: int = 1
    rated_voltage_v: float = 24.0
    rated_speed_rpm: float = 59000.0
    nominal_hall_shift_deg: float = 0.0
    ain_range_v: float = 10.0
    servo_target_rpm: float = 1800.0
    rpm_stable_window: Tuple[float, float] = (1650.0, 1950.0)
    calib_direction: int = 1
    target_angle_deg: float = 2.02
    pass_tolerance_deg: float = 0.25
    max_adjust_iterations: int = 4
    springback_gain: float = 1.22
    deadband_mech_deg: float = 0.08
    max_single_step_mech_deg: float = 15.0
    duty_limit_pct: Tuple[float, float] = (45.0, 55.0)
    inter_phase_tol_deg: float = 3.0
    current_sensitivity_ma_per_deg: float = 4.2
    approved_by: str = "工艺"
    approved_at: str = ""
    bemf_angle_reference: Optional[BemfAngleReference] = None
    bemf_imbalance_limit_pct: float = 3.5

    def to_dict(self) -> dict:
        return {
            "recipe_version": self.recipe_version,
            "model_code": self.model_code,
            "barcode_prefix": self.barcode_prefix,
            "description": self.description,
            "plc_recipe_id": self.plc_recipe_id,
            "pole_pairs": self.pole_pairs,
            "rated_voltage_v": self.rated_voltage_v,
            "rated_speed_rpm": self.rated_speed_rpm,
            "nominal_hall_shift_deg": self.nominal_hall_shift_deg,
            "bemf_angle_reference": self.bemf_angle_reference.value if self.bemf_angle_reference else None,
            "ain_range_v": self.ain_range_v,
            "servo_target_rpm": self.servo_target_rpm,
            "rpm_stable_window": list(self.rpm_stable_window),
            "calib_direction": self.calib_direction,
            "target_angle_deg": round(self.target_angle_deg, 4),
            "pass_tolerance_deg": round(self.pass_tolerance_deg, 4),
            "max_adjust_iterations": self.max_adjust_iterations,
            "springback_gain": round(self.springback_gain, 4),
            "deadband_mech_deg": round(self.deadband_mech_deg, 4),
            "max_single_step_mech_deg": self.max_single_step_mech_deg,
            "duty_limit_pct": list(self.duty_limit_pct),
            "inter_phase_tol_deg": self.inter_phase_tol_deg,
            "bemf_imbalance_limit_pct": self.bemf_imbalance_limit_pct,
            "current_sensitivity_ma_per_deg": self.current_sensitivity_ma_per_deg,
            "approved_by": self.approved_by,
            "approved_at": self.approved_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "MotorRecipe":
        rw = d.get("rpm_stable_window", [1650.0, 1950.0])
        dl = d.get("duty_limit_pct", [45.0, 55.0])
        cdir = d.get("calib_direction", 1)
        bemf_reference = d.get("bemf_angle_reference")
        if isinstance(cdir, str):
            cdir = -1 if cdir.upper() == "CCW" else 1
        return cls(
            recipe_version=str(d.get("recipe_version", "1.0")),
            model_code=str(d.get("model_code", "UNKNOWN")),
            barcode_prefix=str(d.get("barcode_prefix", "")),
            description=str(d.get("description", "")),
            plc_recipe_id=int(d.get("plc_recipe_id", 1)),
            pole_pairs=max(1, int(d.get("pole_pairs", 1))),
            rated_voltage_v=float(d.get("rated_voltage_v", 24.0)),
            rated_speed_rpm=float(d.get("rated_speed_rpm", 60000.0)),
            nominal_hall_shift_deg=float(d.get("nominal_hall_shift_deg", 0.0)),
            ain_range_v=float(d.get("ain_range_v", 10.0)),
            servo_target_rpm=float(d.get("servo_target_rpm", 1800.0)),
            rpm_stable_window=(float(rw[0]), float(rw[1])),
            calib_direction=int(cdir),
            target_angle_deg=float(d.get("target_angle_deg", 0.0)),
            pass_tolerance_deg=float(d.get("pass_tolerance_deg", 0.25)),
            max_adjust_iterations=int(d.get("max_adjust_iterations", 4)),
            springback_gain=float(d.get("springback_gain", 1.20)),
            deadband_mech_deg=float(d.get("deadband_mech_deg", 0.08)),
            max_single_step_mech_deg=float(d.get("max_single_step_mech_deg", 15.0)),
            duty_limit_pct=(float(dl[0]), float(dl[1])),
            inter_phase_tol_deg=float(d.get("inter_phase_tol_deg", 3.0)),
            current_sensitivity_ma_per_deg=float(d.get("current_sensitivity_ma_per_deg", 3.0)),
            approved_by=str(d.get("approved_by", "")),
            approved_at=str(d.get("approved_at", "")),
            bemf_angle_reference=BemfAngleReference(bemf_reference) if bemf_reference is not None else None,
            bemf_imbalance_limit_pct=float(d.get("bemf_imbalance_limit_pct", 3.5)),
        )


@dataclass
class WaveformFrame:
    """单次采集的 6 通道原始波形帧"""
    u_a: np.ndarray
    u_b: np.ndarray
    u_c: np.ndarray
    h_a: np.ndarray
    h_b: np.ndarray
    h_c: np.ndarray
    sample_rate_hz: float
    timestamp: float = 0.0
    source_label: str = ""
    dropped_scans: int = 0
    hall_voltage_v: Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]] = None
    bemf_angle_reference: BemfAngleReference = BemfAngleReference.INPUT_CHANNELS
    serial_number: str = ""


@dataclass
class DspResult:
    """抗占空比 Clarke-Park 核心解算与研发全维诊断结果"""
    # 生产主判据
    direction: int                              # +1=CW, -1=CCW
    rpm_mech: float                             # 实测机械转速 (RPM)
    elec_freq_hz: float                         # 电频率 (Hz)
    used_mech_cycles: int                       # 整机械周期数
    used_elec_cycles: int                       # 整电周期数
    park_angle_deg: float                       # ★ 唯一主判据：抗占空比 Clarke-Park 同步相量角 (°)
    delta_elec_deg: float                       # 电角度偏差: target - park_angle (°)
    delta_net_mech_deg: float                   # 折算净机械偏差角: delta_elec / P (°)
    is_pass: bool                               # 是否落入公差带且无来料异常
    incoming_ok: bool                           # 来料自检是否全部通过
    bemf_ok: bool                               # 反电势幅值正常
    seq_ok: bool                                # 霍尔相序正常
    duty_ok: bool                               # 三路占空比在限值内
    sym_ok: bool                                # 三相 120° 对称度在限值内
    ng_reasons: List[str] = field(default_factory=list)

    # 研发诊断指标
    bemf_peak_v: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    clarke_roundness_pct: float = 100.0         # Clarke 轨迹圆度 (%)
    ke_v_per_krpm: float = 0.0                  # 反电势常数估算 (V/krpm)
    duty_cycles_pct: Tuple[float, float, float] = (50.0, 50.0, 50.0)
    phase_centers_deg: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    inter_phase_deg: Tuple[float, float, float] = (120.0, 120.0, 120.0)
    sector_widths_deg: Dict[str, float] = field(default_factory=dict)  # 6 扇区电角度宽度
    per_pole_angles_deg: List[float] = field(default_factory=list)     # 多对极逐极相量角
    bemf_thd_pct: float = 0.0                   # 反电势 THD (%)
    fft_freqs_hz: Optional[np.ndarray] = None
    fft_bemf_mag: Optional[np.ndarray] = None
    fft_hall_mag: Optional[np.ndarray] = None

    # 绘图辅助轨迹 (已降采样/截取便于 UI 60fps 高速渲染)
    u_alpha: Optional[np.ndarray] = None
    u_beta: Optional[np.ndarray] = None
    mech_theta_deg: Optional[np.ndarray] = None
    hd_trace: Optional[np.ndarray] = None
    hq_trace: Optional[np.ndarray] = None
    root_cause_hints: List[str] = field(default_factory=list)
    bemf_imbalance_pct: float = 0.0
    bemf_bal_ok: bool = True

    @property
    def angle_valid(self) -> bool:
        return self.bemf_ok and self.seq_ok


@dataclass
class IterationStep:
    """单次自动夹爪伺服分度迭代记录"""
    iter_no: int                    # 0=初测, 1..N=第k次修调后复测
    measured_park_deg: float        # 实测相量电角度 (°)
    delta_elec_deg: float           # 距目标电角度差 (°)
    cmd_mech_deg: float             # 本轮结束后下发给 PLC 的伺服机械旋转角 (°)
    actual_moved_mech_deg: float = 0.0  # 下一轮复测验证的实际机械滑移角 (°)


@dataclass
class PlcSnapshot:
    """欧姆龙 NX1P2-9024DT 实时状态快照"""
    connected: bool = False
    step_state: int = 0             # 0=待机,10=等扫码,20=加速,30=稳速可测,40=夹爪分度中,50=分度完,90=完成,99=报警
    actual_rpm: float = 0.0
    iter_count: int = 0
    error_code: int = 0
    scan_unlocked: bool = False
    mode_label: str = "NX1P2"
