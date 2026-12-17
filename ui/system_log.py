"""显示当前运行中的程序状态和 FINS 收发。"""

from collections import deque
from datetime import datetime
from itertools import count

from PySide6.QtCore import Slot
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QCheckBox, QDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout


class SystemLogDialog(QDialog):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("系统日志")
        self.resize(980, 540)
        self.setStyleSheet("""
            QDialog { background: #0b1320; }
            QCheckBox { color: #e6eef8; spacing: 7px; }
            QPlainTextEdit {
                color: #d6e5f4; background: #0c1827;
                border: 1px solid #25384e; border-radius: 6px; padding: 6px;
                selection-background-color: #24536b; font-size: 13px;
            }
        """)
        self._events = deque(maxlen=1200)
        self._routine_events = deque(maxlen=600)
        self._index = count()

        layout = QVBoxLayout(self)
        controls = QHBoxLayout()
        layout.addLayout(controls)
        self.show_routine = QCheckBox("显示轮询和心跳")
        self.show_routine.toggled.connect(self._refresh)
        controls.addWidget(self.show_routine)
        controls.addStretch()
        copy_button = QPushButton("复制当前日志")
        copy_button.clicked.connect(self._copy)
        controls.addWidget(copy_button)
        close_button = QPushButton("关闭")
        close_button.clicked.connect(self.close)
        controls.addWidget(close_button)

        self.output = QPlainTextEdit()
        self.output.setReadOnly(True)
        self.output.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.output.setMaximumBlockCount(self._events.maxlen + self._routine_events.maxlen)
        layout.addWidget(self.output, 1)

    @Slot(str, str, bool)
    def record(self, category: str, message: str, routine: bool = False) -> None:
        stamp = datetime.now().strftime("%H:%M:%S.%f")[:-3]
        line = f"{stamp}  {category}  {message}"
        events = self._routine_events if routine else self._events
        events.append((next(self._index), line))
        if self.isVisible() and (not routine or self.show_routine.isChecked()):
            self.output.appendPlainText(line)

    def open_log(self) -> None:
        self.show()
        self._refresh()
        self.raise_()
        self.activateWindow()

    def _refresh(self) -> None:
        events = self._events
        if self.show_routine.isChecked():
            events = sorted([*events, *self._routine_events])
        self.output.setPlainText("\n".join(line for _, line in events))
        self.output.moveCursor(QTextCursor.MoveOperation.End)

    def _copy(self) -> None:
        QApplication.clipboard().setText(self.output.toPlainText())
