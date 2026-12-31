"""FINS 轮询和握手。T7 采集在独立任务中完成，期间保持 PLC 心跳。"""

import time
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from queue import Empty, Full, Queue
from threading import Event
from typing import Optional

from PySide6.QtCore import QThread, Signal

from drivers.base_device import DeviceConnectionError
from drivers.labjack_t7_driver import LabJackT7Driver
from drivers.plc_fins import FinsPlcDriver
from models.acquisition import AcquisitionReading
from models.calibration import ManualAction, MotorRecipe, PlcMode, PlcSnapshot, PlcStep
from services.acquisition_service import analyze_reading
from services.database import CalibrationDatabase
from services.springback import SpringbackCompensator
from services.test_service import CalibrationDecision, CalibrationService, MeasureDecision


def _next_sequence(written: int, acknowledged: int) -> int:
    sequence = written % 65535 + 1
    return sequence % 65535 + 1 if sequence == acknowledged else sequence


@dataclass
class _SentResult:
    seq: int
    decision: CalibrationDecision
    deadline: float


@dataclass
class _Cycle:
    serial: str
    start_seq: int
    last_measure_seq: int
    start_deadline: float
    compensator: SpringbackCompensator
    test_timeout_s: int = 0
    test_deadline: Optional[float] = None
    initial_angle: Optional[float] = None
    started: bool = False
    ran: bool = False
    sent: Optional[_SentResult] = None
    final: Optional[CalibrationDecision] = None


@dataclass
class _Capture:
    cycle: _Cycle
    snapshot: PlcSnapshot
    future: Future
    valid: bool = True


class StationCoordinatorWorker(QThread):
    snapshot_ready = Signal(object, bool, bool)
    reading_ready = Signal(object, list)
    cycle_finished = Signal(str, str, object, list)
    test_timed_out = Signal(str)
    message_ready = Signal(str)
    traffic_logged = Signal(str, str, bool)
    start_request_handled = Signal()

    ACK_TIMEOUT_S = 5.0

    def __init__(self, base_dir: Path, settings: dict, db: CalibrationDatabase, parent=None) -> None:
        super().__init__(parent)
        self.labjack_cfg = settings["labjack"]
        self.plc_cfg = settings["omron_plc"]
        self.plc = FinsPlcDriver(self.plc_cfg, trace=self.traffic_logged.emit)
        self._closing = Event()
        self._request_stop = Event()
        self._requests = Queue(maxsize=1)
        self._calibration = CalibrationService(base_dir, db)
        self._polarity = int(self.plc_cfg.get("adjust_dir_polarity", 1))
        self._cycle: Optional[_Cycle] = None
        self._capture: Optional[_Capture] = None
        self._mode_pending = None
        self._manual_pending = None
        self._stopping = False
        self._last = PlcSnapshot()
        self._last_notice = ""

    def request_start(self, recipe: MotorRecipe, serial: str, timeout_s: int = 0) -> bool:
        return self._enqueue("start", recipe, serial, timeout_s)

    def request_auto_stop(self) -> None:
        self._request_stop.set()

    def request_mode(self, mode: PlcMode) -> bool:
        return self._enqueue("mode", mode)

    def request_manual(
        self, action: ManualAction, command: int, recipe: MotorRecipe, *, angle_deg: Optional[float] = None,
    ) -> bool:
        return self._enqueue("manual", action, command, recipe, angle_deg)

    def stop(self) -> None:
        self._closing.set()

    def _enqueue(self, action: str, *args) -> bool:
        if self._closing.is_set():
            return False
        try:
            self._requests.put_nowait((action, args))
            return True
        except Full:
            return False

    def _take_request(self):
        try:
            return self._requests.get_nowait()
        except Empty:
            return None

    def _notice(self, message: str) -> None:
        if message != self._last_notice:
            self._last_notice = message
            self.message_ready.emit(message)

    def run(self) -> None:
        if not self.plc_cfg.get("enabled", False):
            return
        interval = max(0.02, self.plc_cfg.get("poll_interval_ms", 50) / 1000.0)
        with ThreadPoolExecutor(max_workers=1, thread_name_prefix="plc-t7") as capture_pool:
            try:
                while not self._closing.is_set():
                    try:
                        self._poll(capture_pool)
                    except DeviceConnectionError as error:
                        self._connection_lost(error)
                        if self._closing.wait(0.3):
                            break
                    self._closing.wait(interval)
            finally:
                try:
                    if self.plc.is_connected and (self._cycle or self._last.auto_running or self._stopping):
                        self.plc.stop_auto(True)
                except DeviceConnectionError as error:
                    self._notice(str(error))
                finally:
                    self.plc.disconnect()

    def _poll(self, capture_pool: ThreadPoolExecutor) -> None:
        was_connected = self.plc.is_connected
        snap = self.plc.read_snapshot()
        self._last = snap
        request = self._take_request()
        try:
            if not was_connected:
                # 连接时从 PLC 读取已写序号及确认序号，不重放排队中的动作。
                if snap.mode_request:
                    self.plc.request_mode(PlcMode.DISABLED)
                self._notice("PLC 已连接 · 按实际模式操作")
            if self._request_stop.is_set():
                self._request_stop.clear()
                self._stopping = True
            stopping = self._service_stop(snap)
            self.plc.send_heartbeat(snap.heartbeat)
            self._service_auxiliary(snap)
            accepting_commands = not stopping and not self._closing.is_set()
            if request is not None:
                if was_connected and accepting_commands:
                    try:
                        self._dispatch(snap, *request)
                    except (ValueError, OverflowError) as error:
                        self._notice(f"指令未下发 · {error}")
                else:
                    self._notice("待下发指令已取消 · PLC 正在重连、停止或退出")
            if accepting_commands:
                self._advance_cycle(snap, capture_pool)
            self.snapshot_ready.emit(
                snap, bool(self._cycle or self._stopping or self._capture),
                bool(self._manual_pending or self._mode_pending),
            )
        finally:
            if request is not None and request[0] == "start":
                self.start_request_handled.emit()

    def _connection_lost(self, error: DeviceConnectionError) -> None:
        self.plc.disconnect()
        self._cancel_capture()
        if self._cycle is not None:
            self._stopping = True
        self._cycle = None
        self._manual_pending = None
        self._mode_pending = None
        request = self._take_request()
        self.snapshot_ready.emit(PlcSnapshot(), bool(self._capture or self._stopping), False)
        if request is not None and request[0] == "start":
            self.start_request_handled.emit()
        if request is not None:
            self._notice("待下发指令已取消 · PLC 通讯中断")
        self._notice(f"PLC 通讯中断 · {error}")

    def _service_stop(self, snap: PlcSnapshot) -> bool:
        cycle = self._cycle
        timeout_message = ""
        if cycle is not None and cycle.test_deadline is not None and time.monotonic() >= cycle.test_deadline:
            timeout_message = f"SN {cycle.serial} 自动测试超时（{cycle.test_timeout_s} 秒）"
        if not (self._stopping or snap.auto_stop_req or timeout_message):
            return False
        self._stopping = True
        self._cycle = None
        self._cancel_capture()
        if timeout_message:
            self.test_timed_out.emit(timeout_message)
        if not snap.auto_stop_req:
            self.plc.stop_auto(True)
            reason = timeout_message or "已请求停止自动测试"
            self._notice(f"{reason} · 等待 PLC 确认零速")
        elif snap.idle:
            self.plc.stop_auto(False)
            self._stopping = False
            self._notice("PLC 已零速且退出循环，自动停止请求已解除")
        return True

    def _dispatch(self, snap: PlcSnapshot, action: str, args: tuple) -> None:
        if action == "start":
            self._start_cycle(snap, *args)
        elif action == "mode":
            self._switch_mode(snap, *args)
        else:
            self._manual_action(snap, *args)

    def _start_cycle(self, snap: PlcSnapshot, recipe: MotorRecipe, serial: str, timeout_s: int = 0) -> None:
        reason = snap.auto_start_block_reason
        if not serial.strip():
            reason = "请先确认 SN"
        elif self._cycle or self._capture or self._mode_pending or self._manual_pending:
            reason = "已有测试或动作正在处理"
        if reason:
            self._notice(f"开始自动测试未下发 · {reason}")
            return
        sequence = _next_sequence(snap.auto_start_seq, snap.auto_start_ack_seq)
        now = time.monotonic()
        cycle = _Cycle(
            serial, sequence, snap.measure_req_seq, now + self.ACK_TIMEOUT_S,
            SpringbackCompensator(recipe, polarity=self._polarity),
            test_timeout_s=timeout_s,
            test_deadline=now + timeout_s if timeout_s else None,
        )
        # 先记下待确认的请求。若写入响应丢失，重连按中止处理。
        self._cycle = cycle
        try:
            self.plc.start_auto(sequence, recipe)
        except (ValueError, OverflowError):
            self._cycle = None
            raise
        self._notice(f"SN {serial} 已发送自动启动序号 {sequence}，等待 PLC 确认")

    def _advance_cycle(self, snap: PlcSnapshot, capture_pool: ThreadPoolExecutor) -> None:
        if self._cycle is None:
            self._cancel_capture()
            return
        cycle = self._cycle
        if snap.faulted or snap.mode != PlcMode.AUTO:
            self._abort_cycle(f"自动测试中止 · {self._fault_text(snap)}")
            return
        if not cycle.started:
            if snap.auto_start_ack_seq != cycle.start_seq:
                if time.monotonic() >= cycle.start_deadline:
                    self._abort_cycle("PLC 未确认自动启动")
                return
            cycle.started = True
            self._notice(f"PLC 已确认启动序号 {cycle.start_seq} · SN {cycle.serial}")

        cycle.ran = cycle.ran or snap.auto_running or snap.step_state not in (PlcStep.IDLE, PlcStep.COMPLETE)
        if cycle.sent is not None:
            self._check_result_ack(snap, cycle)
            if cycle.sent is not None or self._cycle is None:
                return
        if cycle.final is not None:
            if snap.idle and snap.step_state in (PlcStep.IDLE, PlcStep.COMPLETE):
                self._finish_cycle(cycle)
            return
        if snap.idle and snap.step_state in (PlcStep.IDLE, PlcStep.COMPLETE):
            if cycle.ran or time.monotonic() >= cycle.start_deadline:
                self._abort_cycle("PLC 已退出自动循环，未收到有效的终检确认", stop=False)
            return

        if self._capture is not None:
            self._collect_capture(snap)
            return
        sequence = snap.measure_req_seq
        if snap.can_measure and sequence not in (cycle.last_measure_seq, snap.measure_ack_seq, snap.measure_result_seq):
            cycle.last_measure_seq = sequence
            self._capture = _Capture(cycle, snap, capture_pool.submit(self._read_t7, cycle))
            self._notice(f"测角请求 {sequence} · 正在采集 T7 波形")

    def _read_t7(self, cycle: _Cycle) -> AcquisitionReading:
        daq = LabJackT7Driver(self.labjack_cfg)
        recipe = cycle.compensator.recipe
        try:
            daq.start_stream(recipe)
            frame = daq.read_frame()
        finally:
            daq.disconnect()
        frame.serial_number = cycle.serial
        return analyze_reading(frame, recipe, self.labjack_cfg, details=True)

    def _collect_capture(self, snap: PlcSnapshot) -> None:
        capture = self._capture
        if (
            capture.cycle is not self._cycle or not snap.can_measure
            or snap.measure_req_seq != capture.snapshot.measure_req_seq
            or snap.iter_count != capture.snapshot.iter_count
            or snap.measure_ack_seq == capture.snapshot.measure_req_seq
        ):
            capture.valid = False
        if not capture.future.done():
            return
        self._capture = None
        if not capture.valid or self._closing.is_set() or self._request_stop.is_set():
            self._notice("本轮测角请求已失效，等待 PLC 发出新请求")
            return
        reading = None
        error_message = ""
        try:
            reading = capture.future.result()
        except Exception as error:
            error_message = f"T7 采集失败 · {error}"
        cycle = capture.cycle
        decision = self._calibration.evaluate_iteration(
            snap, reading, cycle.compensator, cycle.initial_angle, error_message,
        )
        if self._closing.is_set() or self._request_stop.is_set():
            return
        self.plc.send_decision(snap.measure_req_seq, decision.code, decision.adjust_mech_deg)
        cycle.sent = _SentResult(snap.measure_req_seq, decision, time.monotonic() + self.ACK_TIMEOUT_S)
        self._notice(f"测角结果 {snap.measure_req_seq} 已提交 · 判定 {decision.code.name} · 等待 PLC 确认")

    def _check_result_ack(self, snap: PlcSnapshot, cycle: _Cycle) -> None:
        sent = cycle.sent
        if snap.measure_ack_seq == sent.seq:
            decision = sent.decision
            cycle.sent = None
            cycle.compensator = decision.compensator
            cycle.initial_angle = decision.initial_angle
            if decision.reading is not None:
                self.reading_ready.emit(decision.reading, list(decision.compensator.history))
            if decision.code == MeasureDecision.ADJUST:
                self._notice(decision.message)
            else:
                cycle.final = decision
                self._notice(f"PLC 已确认 {decision.code.name}，等待设备回到待机")
        elif snap.measure_req_seq != sent.seq or snap.step_state in (PlcStep.PREPARE, PlcStep.ACCELERATING):
            cycle.sent = None
            self._notice("PLC 已撤销上一轮测角请求，等待新请求")
        elif time.monotonic() >= sent.deadline:
            self._abort_cycle("PLC 未确认测角结果，已请求中止本轮")

    def _finish_cycle(self, cycle: _Cycle) -> None:
        self._cycle = None
        decision = cycle.final
        try:
            self._calibration.record_cycle(cycle.serial, decision)
        except Exception as error:
            self._notice(f"PLC 已结束 · SN {cycle.serial} 记录保存失败 · {error}")
            return
        self.cycle_finished.emit(decision.code.name, decision.message, decision.result,
                                 list(decision.compensator.history))
        self._notice(f"SN {cycle.serial} · {decision.code.name} · {decision.message}")

    def _abort_cycle(self, message: str, *, stop: bool = True) -> None:
        self._cycle = None
        self._stopping = stop
        self._cancel_capture()
        self._notice(message)

    def _cancel_capture(self) -> None:
        if self._capture is None:
            return
        self._capture.valid = False
        if self._capture.future.done() or self._capture.future.cancel():
            self._capture = None

    def _switch_mode(self, snap: PlcSnapshot, mode: PlcMode) -> None:
        reason = snap.mode_switch_block_reason(mode)
        if self._cycle or self._capture or self._manual_pending or self._mode_pending:
            reason = "已有测试或动作正在处理"
        if reason:
            self._notice(f"模式切换未下发 · {reason}")
            return
        self.plc.request_mode(mode)
        self._mode_pending = (mode, time.monotonic() + self.ACK_TIMEOUT_S)
        self._notice("已请求切换模式，等待 PLC 确认")

    def _manual_action(
        self, snap: PlcSnapshot, action: ManualAction, command: int, recipe: MotorRecipe,
        angle_deg: Optional[float] = None,
    ) -> None:
        reason = snap.manual_block_reason
        if self._cycle or self._capture or self._mode_pending:
            reason = "已有测试或模式切换正在处理"
        elif self._manual_pending and (action, command) != (ManualAction.DRAG, 2):
            reason = "上一条手动动作正在等待反馈"
        if reason:
            self._notice(f"手动动作未下发 · {reason}")
            return
        sequence = _next_sequence(snap.manual_cmd_seq, snap.manual_ack_seq)
        if action is ManualAction.SERVO_INDEX:
            self.plc.send_manual(action, command, sequence, recipe, angle_deg=angle_deg)
            message = f"已发送伺服相对旋转 {angle_deg:+.3f}° · 手动序号 {sequence}"
        else:
            self.plc.send_manual(action, command, sequence, recipe)
            message = f"已发送手动动作 {sequence}"
        self._manual_pending = (sequence, time.monotonic() + self.ACK_TIMEOUT_S)
        self._notice(f"{message}，等待 PLC 确认")

    def _service_auxiliary(self, snap: PlcSnapshot) -> None:
        now = time.monotonic()
        if self._mode_pending:
            mode, deadline = self._mode_pending
            if snap.mode == mode or now >= deadline:
                self.plc.request_mode(PlcMode.DISABLED)
                self._mode_pending = None
                self._notice(f"PLC 已切换至{snap.mode_name}模式" if snap.mode == mode else "PLC 未确认模式切换")
        if self._manual_pending:
            sequence, deadline = self._manual_pending
            status = snap.manual_cmd_status if snap.manual_ack_seq == sequence else 0
            if status in (None, 2, 3) or (status != 1 and now >= deadline):
                self._manual_pending = None
                messages = {
                    None: "PLC 已确认收到 · 执行状态点位未配置",
                    2: "PLC 手动动作完成",
                    3: f"PLC 手动动作拒绝 · {self._fault_text(snap)}",
                }
                self._notice(f"手动序号 {sequence} · {messages.get(status, 'PLC 未确认手动动作')}")

    @staticmethod
    def _fault_text(snap: PlcSnapshot) -> str:
        if snap.error_code:
            return f"故障码 {snap.error_code}"
        if snap.step_state == PlcStep.FAULT:
            return "工装故障"
        return "请核对 PLC 模式和工装状态"
