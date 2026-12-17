"""操作员的 PLC 模式、自动测试和手动机构操作。"""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from models.calibration import ManualAction, PlcMode, PlcSnapshot, PlcStatus


class PlcControls(QFrame):
    start_requested = Signal()
    stop_requested = Signal()
    mode_requested = Signal(object)
    manual_requested = Signal(object, int)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setProperty("role", "panel")
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 5, 10, 5)
        layout.setSpacing(4)
        auto_row = QHBoxLayout()
        layout.addLayout(auto_row)
        self.status = QLabel("正在连接 PLC")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        auto_row.addWidget(self.status, 1)

        self.mode_buttons = {
            PlcMode.MANUAL: QPushButton("切换手动"),
            PlcMode.AUTO: QPushButton("切换自动"),
        }
        for mode, button in self.mode_buttons.items():
            auto_row.addWidget(button)
            button.clicked.connect(lambda _checked=False, mode=mode: self.mode_requested.emit(mode))
        self.start_button = QPushButton("开始自动测试")
        self.stop_button = QPushButton("停止自动测试")
        self.start_button.clicked.connect(self.start_requested)
        self.stop_button.clicked.connect(self.stop_requested)
        auto_row.addWidget(self.start_button)
        auto_row.addWidget(self.stop_button)

        self.manual_panel = QWidget()
        manual_row = QHBoxLayout(self.manual_panel)
        manual_row.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.manual_panel)
        self.manual_status = QLabel()
        manual_row.addWidget(self.manual_status, 1)
        self.manual_buttons = {}
        for action, labels in (
            (ManualAction.DRAG, ("启动反拖", "停止反拖")),
            (ManualAction.MOTOR_CLAMP, ("夹紧电机", "松开电机")),
            (ManualAction.MAGNET_CLAMP, ("夹紧磁钢", "松开磁钢")),
        ):
            for command, label in enumerate(labels, 1):
                button = QPushButton(label)
                self.manual_buttons[action, command] = button
                manual_row.addWidget(button)
                button.clicked.connect(
                    lambda _checked=False, action=action, command=command: self.manual_requested.emit(action, command)
                )

    def update_state(
        self, snap: PlcSnapshot, *, live: bool, busy: bool, auxiliary_pending: bool, can_start: bool,
    ) -> None:
        mode_name = {PlcMode.DISABLED: "禁止", PlcMode.MANUAL: "手动", PlcMode.AUTO: "自动"}
        if snap.connected:
            state = snap.status_word
            rpm = f"{snap.actual_rpm:+.0f}" if snap.actual_rpm else "0"
            parts = [f"PLC {mode_name.get(snap.mode, '未知模式')}", f"{rpm} RPM"]
            if state & PlcStatus.START_READY:
                parts.append("启动就绪")
            if state & PlcStatus.PART_PRESENT:
                parts.append("工件在位")
            if snap.faulted:
                parts.append(f"故障码 {snap.error_code}" if snap.error_code else "工装故障")
            self.status.setText(" · ".join(parts))
            self.status.setToolTip(self._fixture_status(snap))
        else:
            self.status.setText("PLC 未连接")
            self.status.setToolTip("")

        commands_enabled = live and snap.connected
        self.start_button.setEnabled(commands_enabled and can_start)
        self.stop_button.setEnabled(
            commands_enabled and (busy or snap.auto_running or snap.auto_stop_req == 1)
        )
        can_switch = commands_enabled and snap.idle and not busy and not auxiliary_pending
        for mode, button in self.mode_buttons.items():
            button.setEnabled(can_switch and snap.mode_request is not None and snap.mode != mode)
            button.setToolTip("请填写模式切换请求的现场 DM" if snap.mode_request is None else "")

        self.manual_panel.setVisible(snap.connected and snap.mode == PlcMode.MANUAL)
        manual_mapped = snap.manual_cmd_seq is not None
        self.manual_status.setText(
            ("等待动作反馈" if auxiliary_pending else "手动机构") if manual_mapped else "手动点位待配置"
        )
        can_manual = commands_enabled and snap.mode == PlcMode.MANUAL and manual_mapped and not busy
        stopped = bool(snap.status_word & PlcStatus.ZERO_SPEED)
        for (action, command), button in self.manual_buttons.items():
            stop_drag = action is ManualAction.DRAG and command == 2
            interlocked = action.needs_zero_speed(command) and not stopped
            button.setEnabled(can_manual and (stop_drag or (not interlocked and not auxiliary_pending and not snap.faulted)))

    @staticmethod
    def _fixture_status(snap: PlcSnapshot) -> str:
        labels = (
            (PlcStatus.MOTOR_CLAMPED, "电机夹紧到位"), (PlcStatus.MOTOR_RELEASED, "电机松开到位"),
            (PlcStatus.MAGNET_CLAMPED, "磁钢夹紧到位"), (PlcStatus.MAGNET_RELEASED, "磁钢松开到位"),
            (PlcStatus.SERVO_READY, "伺服就绪"), (PlcStatus.ZERO_SPEED, "轴零速"),
            (PlcStatus.STABLE_SPEED, "稳速"), (PlcStatus.INDEX_REACHED, "分度到位"),
            (PlcStatus.PRESSURE_OK, "气压正常"), (PlcStatus.SAFETY_OK, "安全回路正常"),
            (PlcStatus.DRAG_RUNNING, "反拖运行"), (PlcStatus.AUTO_RUNNING, "自动循环运行"),
        )
        return " · ".join(label for flag, label in labels if snap.status_word & flag)
