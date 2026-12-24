# -*- coding: utf-8 -*-
"""全局核心数据模型定义"""

from dataclasses import dataclass, field
from enum import Enum, IntEnum, IntFlag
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
    plc_drag_direction: Optional[int] = None

    @property
    def drag_direction_command(self) -> int:
        return self.calib_direction if self.plc_drag_direction is None else self.plc_drag_direction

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
            "plc_drag_direction": self.plc_drag_direction,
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
            plc_drag_direction=d.get("plc_drag_direction"),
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
    direction: int                              # 反电势空间相位递增为 +1，递减为 -1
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


class PlcMode(IntEnum):
    """上位机模式及 pc_mode_request 编号。PLC 反馈由驱动转换。"""

    DISABLED = 0
    MANUAL = 1
    AUTO = 2


class PlcStep(IntEnum):
    IDLE = 0
    PREPARE = 10
    ACCELERATING = 20
    MEASURE = 30
    ADJUSTING = 40
    ADJUSTED = 50
    COMPLETE = 90
    FAULT = 99


class PlcStatus(IntFlag):
    START_READY = 1 << 0
    PART_PRESENT = 1 << 1
    MOTOR_CLAMPED = 1 << 2
    MOTOR_RELEASED = 1 << 3
    MAGNET_CLAMPED = 1 << 4
    MAGNET_RELEASED = 1 << 5
    SERVO_READY = 1 << 6
    ZERO_SPEED = 1 << 7
    STABLE_SPEED = 1 << 8
    INDEX_REACHED = 1 << 9
    PRESSURE_OK = 1 << 10
    SAFETY_OK = 1 << 11
    DRAG_RUNNING = 1 << 12
    AUTO_RUNNING = 1 << 13


class ManualAction(Enum):
    DRAG = "pc_manual_drag_cmd"
    MOTOR_CLAMP = "pc_manual_motor_clamp_cmd"
    MAGNET_CLAMP = "pc_manual_magnet_clamp_cmd"

    def needs_zero_speed(self, command: int) -> bool:
        return self is ManualAction.MAGNET_CLAMP or (self is ManualAction.MOTOR_CLAMP and command == 2)


@dataclass(frozen=True)
class PlcSnapshot:
    """欧姆龙 NX1P2-9024DT 实时状态快照"""
    connected: bool = False
    step_state: int = PlcStep.IDLE
    actual_rpm: float = 0.0
    iter_count: int = 0
    error_code: Optional[int] = None
    mode_label: str = "NX1P2"
    mode: int = PlcMode.DISABLED
    status_word: PlcStatus = PlcStatus(0)
    heartbeat: int = 0
    auto_start_seq: int = 0
    auto_start_ack_seq: int = 0
    auto_stop_req: int = 0
    measure_req_seq: int = 0
    measure_result_seq: int = 0
    measure_ack_seq: int = 0
    manual_cmd_seq: Optional[int] = None
    manual_ack_seq: Optional[int] = None
    manual_cmd_status: Optional[int] = None
    mode_request: Optional[int] = None

    @property
    def mode_name(self) -> str:
        return {PlcMode.DISABLED: "禁止", PlcMode.MANUAL: "手动", PlcMode.AUTO: "自动"}.get(self.mode, "未知模式")

    @property
    def auto_running(self) -> bool:
        return bool(self.status_word & PlcStatus.AUTO_RUNNING)

    @property
    def idle(self) -> bool:
        active = PlcStatus.AUTO_RUNNING | PlcStatus.DRAG_RUNNING
        return bool(self.status_word & PlcStatus.ZERO_SPEED) and not (self.status_word & active)

    @property
    def faulted(self) -> bool:
        return bool(self.error_code) or self.step_state == PlcStep.FAULT

    @property
    def can_start(self) -> bool:
        return not self.auto_start_block_reason

    @property
    def auto_start_block_reason(self) -> str:
        if not self.connected:
            return "请先连接 PLC"
        if self.mode != PlcMode.AUTO:
            return f"PLC 当前处于{self.mode_name}模式，请选择自动模式"
        if self.faulted:
            return f"PLC 工装故障，故障码 {self.error_code}" if self.error_code else "PLC 处于故障步序"
        if self.auto_stop_req:
            return "D3512 停止请求尚未解除"
        if not self.status_word & PlcStatus.START_READY:
            return "PLC 未报告启动就绪（D3527 bit 0）"
        if not self.status_word & PlcStatus.ZERO_SPEED:
            return "PLC 未确认轴零速（D3527 bit 7）"
        if not self.idle:
            return "PLC 仍在反拖或运行自动循环（D3527 bit 12／13）"
        if self.step_state not in (PlcStep.IDLE, PlcStep.PREPARE):
            return f"PLC 步序 D3513={self.step_state}，等待步序 0 或 10"
        return ""

    def mode_switch_block_reason(self, mode: PlcMode) -> str:
        if self.mode == mode:
            return f"PLC 已处于{self.mode_name}模式"
        if self.mode_request is None:
            return "模式切换请求点位 pc_mode_request 未配置，可用设备实体按钮切换"
        if not self.idle:
            return "模式切换需等待工位空闲且 PLC 确认轴零速"
        return ""

    def manual_block_reason(self, action: ManualAction, command: int) -> str:
        if self.manual_cmd_seq is None:
            return "手动命令、请求序号或确认序号的现场 DM 尚未配齐"
        if self.mode != PlcMode.MANUAL:
            return f"PLC 当前处于{self.mode_name}模式，请选择手动模式"
        if action.needs_zero_speed(command) and not self.status_word & PlcStatus.ZERO_SPEED:
            return "PLC 未确认轴零速（D3527 bit 7）"
        if self.faulted and (action, command) != (ManualAction.DRAG, 2):
            return f"PLC 工装故障，故障码 {self.error_code}" if self.error_code else "PLC 处于故障步序"
        return ""

    @property
    def can_measure(self) -> bool:
        return (
            self.connected and self.mode == PlcMode.AUTO and self.step_state == PlcStep.MEASURE
            and bool(self.status_word & PlcStatus.STABLE_SPEED) and not self.faulted and not self.auto_stop_req
        )
