"""实测采集、生产记录及研发分析的主窗口。"""

import time
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QSize, Qt, QTimer, Slot
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow,
    QMessageBox, QPushButton, QStackedWidget, QTabWidget, QVBoxLayout, QWidget,
)

from models.acquisition import AcquisitionReading
from models.calibration import MANUAL_SERVO_MAX_ANGLE_DEG, ManualAction, MotorRecipe, PlcMode, PlcSnapshot
from services.acquisition_service import combine_bidirectional_measurements
from services.config_service import MAX_AUTO_TEST_TIMEOUT_S, ConfigAndRecipeManager
from services.database import CalibrationDatabase
from ui.analysis_theme import INDUSTRIAL_DARK_QSS
from ui.capture_view import CaptureView
from ui.plc_controls import PlcControls
from ui.production_view import ProductionOperatorView
from ui.rd_view import RdEngineerWorkspace
from ui.system_log import SystemLogDialog
from ui.theme import ACQUISITION_QSS
from workers.acquisition_worker import ManualRecordWorker


class MainCalibratorWindow(QMainWindow):
    def __init__(self, base_dir: Path) -> None:
        super().__init__()
        self.base_dir = base_dir
        self.cfg_mgr = ConfigAndRecipeManager(base_dir)
        self.db = CalibrationDatabase(base_dir / "data" / "calibrator.db")
        self.capture = CaptureView(base_dir, self.cfg_mgr)
        self.ui = self.capture.ui
        self.active_recipe = self.cfg_mgr.get_recipe(self.ui.recipeCombo.currentText()) or MotorRecipe()
        self.prod_view = ProductionOperatorView(self.db, self.active_recipe)
        self.rd_view = RdEngineerWorkspace(
            base_dir, self.cfg_mgr, self.db, self.active_recipe,
            self._request_single_capture, self._request_bidirectional, self._on_recipe_saved,
        )

        self._latest_reading = None
        self._record_worker = None
        self._plc_worker = None
        self._plc_snapshot = PlcSnapshot()
        self._station_busy = False
        self._station_start_pending = False
        self._plc_aux_pending = False
        self._plc_disconnecting = False
        self._last_plc_log_state = ""
        self._confirmed_sn = ""
        self._pending_recipe = ""
        self._closing = False
        self._research_unlocked = False
        self._direction_capture = 0
        self._next_direction = 0
        self._cw_result = None
        self._single_requested = False

        self.setWindowTitle("BLDC 霍尔磁钢标定上位机")
        self.setMinimumSize(1000, 560)
        available = self.screen().availableSize() - QSize(12, 40)
        self.resize(QSize(1320, 870).boundedTo(available))
        self.setStyleSheet(ACQUISITION_QSS)
        self.prod_view.setStyleSheet(INDUSTRIAL_DARK_QSS)
        self.rd_view.setStyleSheet(INDUSTRIAL_DARK_QSS)
        self.system_log = SystemLogDialog(self)
        self._build_shell()
        self.capture.reading_ready.connect(self._on_reading)
        self.capture.activity_changed.connect(self._on_activity_changed)
        self.rd_view.activity_changed.connect(self._on_activity_changed)
        self.capture.acquisition_finished.connect(self._on_capture_finished)
        self.ui.recipeCombo.currentTextChanged.connect(self._recipe_changed)
        self.prod_view.btn_record.clicked.connect(self._record_current)
        self.live_record_button.clicked.connect(self._record_current)
        self._refresh_controls()
        self.system_log.record("程序", "上位机已启动")

    def _build_shell(self) -> None:
        shell = QWidget()
        shell.setObjectName("appShell")
        self.setCentralWidget(shell)
        column = QVBoxLayout(shell)
        column.setContentsMargins(16, 12, 16, 9)
        column.setSpacing(8)

        toolbar = QFrame()
        toolbar.setProperty("role", "panel")
        row = QHBoxLayout(toolbar)
        row.setContentsMargins(12, 8, 12, 8)
        row.addWidget(QLabel("电机 SN"))
        self.sn_edit = QLineEdit()
        self.sn_edit.setObjectName("serialNumberEdit")
        self.sn_edit.setPlaceholderText("手动输入，或扫码后回车")
        self.sn_edit.setClearButtonEnabled(True)
        self.sn_edit.setMinimumWidth(205)
        self.sn_edit.returnPressed.connect(self._confirm_serial)
        self.sn_edit.textChanged.connect(self._on_serial_edited)
        row.addWidget(self.sn_edit, stretch=1)

        self.btn_confirm_sn = QPushButton("确认 SN")
        self.btn_confirm_sn.clicked.connect(self._confirm_serial)
        row.addWidget(self.btn_confirm_sn)
        row.addSpacing(8)
        row.addWidget(self.ui.modelLabel)
        row.addWidget(self.ui.recipeCombo)
        row.addWidget(self.ui.recipeDetail)

        self.btn_plc = QPushButton("连接 PLC")
        self.btn_plc.clicked.connect(self._toggle_plc)
        plc_enabled = bool(self.cfg_mgr.settings["omron_plc"].get("enabled", False))
        self.btn_plc.setVisible(plc_enabled)
        row.addWidget(self.btn_plc)
        self.btn_system_log = QPushButton("系统日志")
        self.btn_system_log.clicked.connect(self.system_log.open_log)
        row.addWidget(self.btn_system_log)
        self.btn_mode_switch = QPushButton("研发分析")
        self.btn_mode_switch.clicked.connect(self._toggle_research)
        row.addWidget(self.btn_mode_switch)
        column.addWidget(toolbar)

        self.plc_controls = PlcControls(self)
        self.plc_controls.setVisible(plc_enabled)
        self.plc_controls.set_test_timeout(self.cfg_mgr.auto_test_timeout_s)
        self.plc_controls.start_requested.connect(self._start_plc_test)
        self.plc_controls.stop_requested.connect(self._stop_plc_test)
        self.plc_controls.test_timeout_requested.connect(self._set_test_timeout)
        self.plc_controls.mode_requested.connect(self._request_plc_mode)
        self.plc_controls.manual_requested.connect(self._request_plc_manual)
        self.plc_controls.manual_index_requested.connect(self._request_plc_index)
        column.addWidget(self.plc_controls)

        self.status = QLabel("手动反拖 · 可直接查看波形，确认 SN 后可保存实测记录")
        self.status.setProperty("role", "muted")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        column.addWidget(self.status)

        self.operator_tabs = QTabWidget()
        self.operator_tabs.setObjectName("operatorTabs")
        self.operator_tabs.setDocumentMode(True)
        self.operator_tabs.tabBar().setDrawBase(False)
        self.operator_tabs.setStyleSheet(
            "QTabWidget#operatorTabs::pane { border:0; }"
            "QTabBar::tab { color:#a2b4c9; background:#142236; "
            "padding:7px 15px; margin-right:3px; border-radius:5px; }"
            "QTabBar::tab:selected { color:#79ddf6; background:#1c364c; }"
        )
        self.operator_tabs.addTab(self.capture, "实时采集")
        self.operator_tabs.addTab(self.prod_view, "标定与记录")
        self.live_record_button = QPushButton("记录本次测量")
        self.ui.controlsLayout.addWidget(self.live_record_button)
        self.stack = QStackedWidget()
        self.stack.addWidget(self.operator_tabs)
        self.stack.addWidget(self.rd_view)
        column.addWidget(self.stack, stretch=1)

    def _on_serial_edited(self) -> None:
        self._refresh_controls()

    @Slot()
    def _confirm_serial(self) -> None:
        sn = self.sn_edit.text().strip()
        if self._closing or self._record_worker is not None:
            return
        if not sn:
            self.status.setText("输入或扫描电机 SN 后按回车")
            return
        if sn == self._confirmed_sn:
            return
        if self._station_busy or self._station_start_pending:
            self.status.setText("当前工件正在闭环，结束后可确认下一台 SN")
            return
        if self.db.barcode_exists(sn):
            answer = QMessageBox.question(self, "重复 SN", f"{sn} 已有合格实测记录。是否复测？")
            if answer != QMessageBox.StandardButton.Yes:
                self.sn_edit.setText(self._confirmed_sn)
                self.sn_edit.selectAll()
                return

        self._confirmed_sn = sn
        self.sn_edit.setText(sn)
        self.capture.serial_number = sn
        self.capture.serial_since = time.time()
        self._latest_reading = None
        self.prod_view.clear_measurement(f"已登记 SN {sn} · 等待测量")
        matched = self.cfg_mgr.match_recipe_by_barcode(sn)
        if matched is not None and matched.model_code != self.active_recipe.model_code:
            if self.capture.acquiring:
                self._pending_recipe = matched.model_code
                self.capture.stop_acquisition()
                self.status.setText(f"SN {sn} 匹配 {matched.model_code}，正在切换采集配置")
                self._refresh_controls()
                return
            self.ui.recipeCombo.setCurrentText(matched.model_code)
        self.status.setText(f"已确认 SN {sn} · {self.active_recipe.model_code}")
        self._refresh_controls()

    def _recipe_changed(self, code: str) -> None:
        recipe = self.cfg_mgr.get_recipe(code)
        if recipe is None:
            return
        self.active_recipe = recipe
        self._latest_reading = None
        self.capture.serial_since = time.time()
        self.prod_view.set_recipe(recipe)
        self.rd_view.load_recipe_into_form(recipe)
        self._refresh_controls()

    def _on_recipe_saved(self, recipe: MotorRecipe) -> None:
        if self.capture.acquiring:
            self._pending_recipe = recipe.model_code
            self.capture.stop_acquisition()
            return
        self._select_saved_recipe(recipe.model_code)

    def _select_saved_recipe(self, code: str) -> None:
        combo = self.ui.recipeCombo
        if combo.findText(code) < 0:
            combo.addItem(code)
        if combo.currentText() == code:
            self.capture._show_recipe()
            self._recipe_changed(code)
        else:
            combo.setCurrentText(code)

    @Slot(object)
    def _on_reading(self, reading: AcquisitionReading) -> None:
        self._apply_reading(reading, [])
        if self._single_requested:
            self._single_requested = False
            if reading.result is None:
                self.status.setText(reading.analysis_note)
        if self._direction_capture:
            self._finish_direction_capture(reading)

    def _apply_reading(self, reading: AcquisitionReading, iterations: list) -> None:
        self._latest_reading = reading
        result = reading.result
        if result is None:
            self.prod_view.clear_measurement(reading.analysis_note)
        else:
            self.prod_view.on_measurement(reading.frame, result, iterations)
        if self.stack.currentWidget() is self.rd_view and not self.rd_view.displaying_file:
            if result is not None and result.angle_valid:
                self.rd_view.on_measurement(reading.frame, result, iterations)
            else:
                self.rd_view.show_raw_reading(reading.frame, reading.analysis_note)
        self._refresh_controls()

    def _can_record(self) -> bool:
        return (
            not self._closing and self._record_worker is None and self._can_use_local_t7()
            and bool(self._confirmed_sn) and self.sn_edit.text().strip() == self._confirmed_sn
            and self._latest_reading is not None and self._latest_reading.result is not None
            and self.capture.captured_serial == self._confirmed_sn
            and self.capture.captured_model == self.active_recipe.model_code
        )

    @Slot()
    def _record_current(self) -> None:
        if not self._can_record():
            return
        reading = self._latest_reading
        worker = ManualRecordWorker(
            self.db, self.base_dir, self._confirmed_sn, self.active_recipe,
            reading.frame, reading.result, self,
        )
        worker.saved.connect(self._on_manual_record_saved)
        worker.failed.connect(self.status.setText)
        worker.finished.connect(self._on_record_finished)
        self._record_worker = worker
        self.status.setText(f"正在保存 SN {self._confirmed_sn} 的实测记录")
        self._refresh_controls()
        worker.start()

    @Slot(str, str, object)
    def _on_manual_record_saved(self, status: str, message: str, result) -> None:
        self.prod_view.on_cycle_finished(status, message, result, [])
        self.status.setText(f"{message} · {status}")
        self._consume_serial()

    def _consume_serial(self) -> None:
        self._confirmed_sn = ""
        self.capture.serial_number = ""
        self.capture.serial_since = time.time()
        self.sn_edit.clear()
        self.sn_edit.setFocus()

    @Slot()
    def _on_record_finished(self) -> None:
        worker = self._record_worker
        self._record_worker = None
        worker.deleteLater()
        self._on_activity_changed()

    @Slot()
    def _toggle_research(self) -> None:
        if self.stack.currentWidget() is self.rd_view:
            self.stack.setCurrentWidget(self.operator_tabs)
            self.btn_mode_switch.setText("研发分析")
            return
        if not self._research_unlocked:
            try:
                password = self.cfg_mgr.engineer_password()
            except (OSError, UnicodeError):
                QMessageBox.warning(self, "研发权限", "无法读取研发密码配置。请检查 .env 可读并以 UTF-8 保存。")
                return
            if not password:
                QMessageBox.warning(
                    self, "研发权限",
                    "研发密码尚未配置。Windows 可双击「配置研发密码.bat」设置。\n"
                    f"配置文件在 {self.cfg_mgr.engineer_password_file()}",
                )
                return
            entered, ok = QInputDialog.getText(
                self, "研发权限", "请输入工程师密码", QLineEdit.EchoMode.Password,
            )
            if not ok:
                return
            if entered != password:
                QMessageBox.warning(self, "研发权限", "工程师密码不正确。")
                return
            self._research_unlocked = True
        self.stack.setCurrentWidget(self.rd_view)
        self.btn_mode_switch.setText("返回生产")
        if self._latest_reading is not None:
            self._apply_reading(self._latest_reading, [])

    def _request_single_capture(self) -> None:
        self.rd_view.displaying_file = False
        self._single_requested = True
        self.capture.request_single_frame()

    def _request_bidirectional(self) -> None:
        if self._direction_capture or self._next_direction:
            return
        self._cw_result = None
        self.rd_view.displaying_file = False
        self._next_direction = 1
        if self.capture.acquiring:
            self.capture.stop_acquisition()
        else:
            self._prompt_for_direction()

    def _prompt_for_direction(self) -> None:
        if self._closing or not self._next_direction:
            return
        direction, self._next_direction = self._next_direction, 0
        text = "CW" if direction == 1 else "CCW"
        answer = QMessageBox.question(
            self, "双向实测", f"在工装侧手动切换至 {text} 并稳定反拖后，点击 Yes 采集。",
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._direction_capture = direction
            self.capture.request_single_frame()
        self._refresh_controls()

    def _finish_direction_capture(self, reading: AcquisitionReading) -> None:
        direction, self._direction_capture = self._direction_capture, 0
        result = reading.result
        if result is None or not result.angle_valid or result.direction != direction:
            self.status.setText(reading.analysis_note or "本帧转向与要求不符，请重新执行双向测量")
        elif direction == 1:
            self._cw_result = result
            self._next_direction = -1
        elif self._cw_result is not None:
            measurement = combine_bidirectional_measurements(self._cw_result, result)
            self._cw_result = None
            QTimer.singleShot(0, lambda: self.rd_view.on_bidir_result(measurement))

    @Slot()
    def _on_capture_finished(self) -> None:
        self._single_requested = False
        self._direction_capture = 0
        if self._pending_recipe:
            code, self._pending_recipe = self._pending_recipe, ""
            self._select_saved_recipe(code)
            self.status.setText(f"已切换至 {code}，可开始采集")
        if self._next_direction:
            QTimer.singleShot(0, self._prompt_for_direction)
        self._refresh_controls()

    @Slot()
    def _toggle_plc(self) -> None:
        if self._closing or self._plc_disconnecting:
            self._reject_plc("PLC 连接操作", "正在关闭 PLC 会话")
            return
        if self._plc_worker is not None:
            self._plc_disconnecting = True
            self._on_plc_message("已请求断开 PLC，正在释放通讯")
            self._plc_worker.stop()
            self._refresh_controls()
            return
        if not self.cfg_mgr.settings["omron_plc"].get("enabled"):
            self._reject_plc("连接 PLC", "PLC 功能未启用")
            return
        if self.capture.busy or self._record_worker is not None:
            self._reject_plc("连接 PLC", "请先结束实时采集和记录保存")
            return
        from workers.station_controller import StationCoordinatorWorker

        worker = StationCoordinatorWorker(self.base_dir, self.cfg_mgr.settings, self.db, self)
        self._plc_worker = worker
        worker.snapshot_ready.connect(self._on_station_state)
        worker.start_request_handled.connect(self._on_station_start_handled)
        worker.reading_ready.connect(self._on_station_reading)
        worker.cycle_finished.connect(self._on_station_cycle_finished)
        worker.test_timed_out.connect(self._on_station_test_timeout)
        worker.message_ready.connect(self._on_plc_message)
        worker.traffic_logged.connect(self.system_log.record)
        worker.finished.connect(self._on_plc_finished)
        self.operator_tabs.setCurrentWidget(self.prod_view)
        self.btn_plc.setText("断开 PLC")
        settings = self.cfg_mgr.settings["omron_plc"]
        self._on_plc_message(f"正在连接 PLC · {settings.get('ip_address', '地址未配置')}:{settings.get('port', '端口未配置')}")
        worker.start()
        self._refresh_controls()

    def _can_use_local_t7(self) -> bool:
        return self._plc_worker is None or (
            self._plc_snapshot.connected and self._plc_snapshot.mode == PlcMode.MANUAL
            and not self._station_busy and not self._plc_disconnecting
        )

    def _plc_connection_block(self) -> str:
        if self._closing or self._plc_disconnecting:
            return "正在关闭 PLC 会话"
        if self._plc_worker is None or not self._plc_snapshot.connected:
            return "请先连接 PLC"
        return ""

    def _plc_start_block(self) -> str:
        reason = self._plc_connection_block()
        if reason:
            return reason
        if self._station_busy or self._station_start_pending or self._plc_aux_pending:
            return "已有测试或动作正在处理"
        if not self._confirmed_sn or self.sn_edit.text().strip() != self._confirmed_sn:
            return "请先确认当前 SN"
        if self.capture.busy or self._record_worker is not None:
            return "请先结束实时采集和记录保存"
        return self._plc_snapshot.auto_start_block_reason

    @Slot(str)
    def _on_plc_message(self, message: str) -> None:
        self.status.setText(message)
        self.system_log.record("程序", message)

    def _reject_plc(self, command: str, reason: str) -> None:
        self._on_plc_message(f"{command}未下发 · {reason}")

    @Slot()
    def _start_plc_test(self) -> None:
        reason = self._plc_start_block()
        if reason:
            self._reject_plc("开始自动测试", reason)
            return
        if not self._plc_worker.request_start(self.active_recipe, self._confirmed_sn, self.cfg_mgr.auto_test_timeout_s):
            self._reject_plc("开始自动测试", "已有指令等待下发")
            return
        self._latest_reading = None
        self.prod_view.clear_measurement(f"SN {self._confirmed_sn} · 等待 PLC 启动确认")
        self.stack.setCurrentWidget(self.operator_tabs)
        self.operator_tabs.setCurrentWidget(self.prod_view)
        self.btn_mode_switch.setText("研发分析")
        self._station_start_pending = True
        self._on_plc_message(f"开始自动测试已排队 · SN {self._confirmed_sn}")
        self._refresh_controls()

    @Slot()
    def _on_station_start_handled(self) -> None:
        self._station_start_pending = False
        self._refresh_controls()

    @Slot(str)
    def _on_station_test_timeout(self, message: str) -> None:
        self._latest_reading = None
        self.prod_view.clear_measurement(message)
        self._refresh_controls()

    @Slot()
    def _set_test_timeout(self) -> None:
        seconds, accepted = QInputDialog.getInt(
            self, "自动测试时限", "整轮自动测试最长用时（秒，0 为不限时，下轮生效）",
            self.cfg_mgr.auto_test_timeout_s, 0, MAX_AUTO_TEST_TIMEOUT_S,
        )
        if not accepted:
            return
        try:
            self.cfg_mgr.save_auto_test_timeout(seconds)
        except (OSError, ValueError) as error:
            QMessageBox.warning(self, "自动测试时限", f"设置保存失败：{error}")
            return
        self.plc_controls.set_test_timeout(seconds)
        limit = f"{seconds} 秒" if seconds else "不限时"
        self._on_plc_message(f"自动测试时限已设置为 {limit} · 下轮生效")

    @Slot()
    def _stop_plc_test(self) -> None:
        reason = self._plc_connection_block()
        if not reason and not (
            self._station_busy or self._station_start_pending
            or self._plc_snapshot.auto_running or self._plc_snapshot.auto_stop_req == 1
        ):
            reason = "当前没有自动循环需要停止"
        if reason:
            self._reject_plc("停止自动测试", reason)
            return
        self._plc_worker.request_auto_stop()
        self._on_plc_message("停止自动测试已请求 · 等待 PLC 停止反馈")

    @Slot(object)
    def _request_plc_mode(self, mode: PlcMode) -> None:
        command = self.plc_controls.mode_buttons[mode].text()
        reason = self._plc_connection_block() or self._plc_snapshot.mode_switch_block_reason(mode)
        if not reason and (self._station_busy or self._station_start_pending or self._plc_aux_pending):
            reason = "已有测试或动作正在处理"
        if reason:
            self._reject_plc(command, reason)
            return
        if not self._plc_worker.request_mode(mode):
            self._reject_plc(command, "已有指令等待下发")
            return
        self._plc_aux_pending = True
        self._on_plc_message(f"{command}已排队")
        self._refresh_controls()

    def _plc_manual_block(self, action: ManualAction, command: int) -> str:
        reason = self._plc_connection_block() or self._plc_snapshot.manual_block_reason
        if not reason and (self._station_busy or self._station_start_pending):
            return "自动测试正在处理"
        if not reason and self._plc_aux_pending and (action, command) != (ManualAction.DRAG, 2):
            return "上一条动作正在等待反馈"
        return reason

    @Slot()
    def _request_plc_index(self) -> None:
        action = ManualAction.SERVO_INDEX
        name = self.plc_controls.manual_index_button.text()
        reason = self._plc_manual_block(action, 1)
        if not reason and self.cfg_mgr.settings["omron_plc"].get("manual_mech_enabled") is not True:
            reason = "PLC 转角程序更新后请启用 manual_mech_enabled"
        if reason:
            self._reject_plc(name, reason)
            return
        angle_deg, accepted = QInputDialog.getDouble(
            self, name, "相对机械角（°，从伺服输出轴端看，正为顺时针）", 0.0,
            -MANUAL_SERVO_MAX_ANGLE_DEG, MANUAL_SERVO_MAX_ANGLE_DEG, 3,
        )
        if not accepted:
            return
        if angle_deg == 0:
            self._reject_plc(name, "请输入非零的机械角度")
            return
        self._request_plc_manual(action, 1, angle_deg=angle_deg)

    @Slot(object, int)
    def _request_plc_manual(self, action: ManualAction, command: int, *, angle_deg: Optional[float] = None) -> None:
        name = self.plc_controls.manual_buttons[action, command].text()
        reason = self._plc_manual_block(action, command)
        if reason:
            self._reject_plc(name, reason)
            return
        if not self._plc_worker.request_manual(action, command, self.active_recipe, angle_deg=angle_deg):
            self._reject_plc(name, "已有指令等待下发")
            return
        self._plc_aux_pending = True
        self._on_plc_message(f"{name}已排队")
        self._refresh_controls()

    @Slot(object, bool, bool)
    def _on_station_state(self, snapshot: PlcSnapshot, busy: bool, auxiliary_pending: bool) -> None:
        self._plc_snapshot = snapshot
        self._station_busy = busy
        self._plc_aux_pending = auxiliary_pending
        automatic = snapshot.mode == PlcMode.AUTO or busy
        if self.prod_view.automatic != automatic:
            self.prod_view.set_automatic(automatic)
        self.prod_view.on_plc_snapshot(snapshot)
        self._log_plc_snapshot(snapshot)
        self._refresh_controls()

    def _log_plc_snapshot(self, snap: PlcSnapshot) -> None:
        state = "未连接"
        if snap.connected:
            state = (
                f"{snap.mode_name} · 步序 D3513={snap.step_state} · 状态字 D3527=0x{snap.status_word:04X}"
                f" · 启动 {snap.auto_start_seq}/{snap.auto_start_ack_seq}"
                f" · 测角请求/结果/确认 {snap.measure_req_seq}/{snap.measure_result_seq}/{snap.measure_ack_seq}"
                f" · 停止 D3512={snap.auto_stop_req} · 调角次数 {snap.iter_count}"
            )
            if snap.manual_cmd_seq is not None:
                manual_status = snap.manual_cmd_status if snap.manual_cmd_status is not None else "未配置"
                state += f" · 手动请求/确认/执行状态 {snap.manual_cmd_seq}/{snap.manual_ack_seq}/{manual_status}"
            if snap.faulted:
                state += f" · 故障码 {snap.error_code}" if snap.error_code else " · PLC 工装故障"
        if state != self._last_plc_log_state:
            self._last_plc_log_state = state
            self.system_log.record("PLC 状态", state)

    @Slot(object, list)
    def _on_station_reading(self, reading, iterations) -> None:
        self._apply_reading(reading, iterations)

    @Slot(str, str, object, list)
    def _on_station_cycle_finished(self, status: str, message: str, result, steps) -> None:
        self.prod_view.on_cycle_finished(status, message, result, steps)
        self._consume_serial()
        self._refresh_controls()

    @Slot()
    def _on_plc_finished(self) -> None:
        worker = self._plc_worker
        self._plc_worker = None
        worker.deleteLater()
        self._plc_snapshot = PlcSnapshot()
        self._station_busy = False
        self._station_start_pending = False
        self._plc_aux_pending = False
        self._plc_disconnecting = False
        self.prod_view.set_automatic(False)
        self.btn_plc.setText("连接 PLC")
        self._on_plc_message("PLC 已断开")
        self._log_plc_snapshot(self._plc_snapshot)
        self._on_activity_changed()

    def _refresh_controls(self) -> None:
        ready = not (self._closing or self._record_worker or self._station_busy or self._station_start_pending)
        self.sn_edit.setEnabled(ready)
        self.btn_confirm_sn.setEnabled(ready and bool(self.sn_edit.text().strip()))
        self.btn_mode_switch.setEnabled(not (self._closing or self._station_busy or self._station_start_pending))
        local_t7 = self._can_use_local_t7()
        if self.capture.manual_enabled != local_t7:
            self.capture.set_manual_enabled(local_t7)
        can_record = self._can_record()
        self.prod_view.btn_record.setEnabled(can_record)
        self.live_record_button.setEnabled(can_record)
        self.ui.recipeCombo.setEnabled(ready and not self.capture.acquiring and self.ui.recipeCombo.count() > 0)
        can_research_capture = not self._closing and not self.rd_view.busy and local_t7 and not (
            self._direction_capture or self._next_direction
        )
        self.rd_view.btn_single.setEnabled(can_research_capture)
        self.rd_view.btn_bidir.setEnabled(can_research_capture)
        self.plc_controls.update_state(self._plc_snapshot, auxiliary_pending=self._plc_aux_pending)

    @Slot()
    def _on_activity_changed(self) -> None:
        self._refresh_controls()
        if self._closing and not self._busy():
            QTimer.singleShot(0, self.close)

    def _busy(self) -> bool:
        return (
            self.capture.busy or self.rd_view.busy or self._record_worker is not None
            or self._plc_worker is not None
        )

    def closeEvent(self, event) -> None:
        if self._busy():
            event.ignore()
            self._closing = True
            self.capture.begin_close()
            self.rd_view.begin_close()
            if self._plc_worker is not None:
                self._plc_worker.stop()
            self._refresh_controls()
            return
        super().closeEvent(event)

    def wait_for_io(self) -> None:
        self.capture.wait_for_io()
        self.rd_view.wait_for_io()
        if self._record_worker is not None:
            self._record_worker.wait()
        if self._plc_worker is not None:
            self._plc_worker.stop()
            self._plc_worker.wait()
