"""LabJack T7 实测主窗口。"""

from datetime import datetime
from math import isfinite
from pathlib import Path
from typing import Optional

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import QFileDialog, QWidget

from drivers.labjack_t7_driver import LabJackT7Driver
from models.acquisition import AcquisitionReading
from models.calibration import MotorRecipe, WaveformFrame
from services.config_service import ConfigAndRecipeManager
from services.waveform_io import waveform_export_filename
from ui.theme import ACQUISITION_QSS
from ui.ui_main import Ui_CaptureView
from ui.waveform_plots import WaveformPlots
from workers.acquisition_worker import AcquisitionWorker, WaveformSaveWorker


class CaptureView(QWidget):
    READY_MESSAGE = "在工装侧手动反拖。点击开始采集即可查看 T7 波形。"
    reading_ready = Signal(object)
    acquisition_finished = Signal()
    activity_changed = Signal()

    def __init__(self, base_dir: Path, cfg_mgr: ConfigAndRecipeManager) -> None:
        super().__init__()
        self.base_dir = base_dir
        self.cfg_mgr = cfg_mgr
        self.labjack_cfg = self.cfg_mgr.settings["labjack"]
        self.ui = Ui_CaptureView()
        self.ui.setupUi(self)
        self.setStyleSheet(ACQUISITION_QSS)

        self._worker: Optional[AcquisitionWorker] = None
        self._save_worker: Optional[WaveformSaveWorker] = None
        self._last_frame: Optional[WaveformFrame] = None
        self._frame_model = ""
        self.serial_number = ""
        self.serial_since = 0.0
        self.manual_enabled = True
        self._stopping = False
        self._closing = False
        self._acquisition_error = ""

        analog_hall = str(self.labjack_cfg.get("hall_input_mode", "FIO")).strip().upper() == "AIN"
        self._analog_hall = analog_hall
        self.plots = WaveformPlots(self.ui.bemfPlotLayout, self.ui.hallPlotLayout, analog_hall)
        self._bemf_values = (self.ui.bemfUValue, self.ui.bemfVValue, self.ui.bemfWValue)
        self._hall_values = (self.ui.hallAValue, self.ui.hallBValue, self.ui.hallCValue)
        for label in (self.ui.analysisNote, self.ui.messageLabel):
            label.setTextFormat(Qt.TextFormat.PlainText)
        self._set_hall_labels()
        self._set_default_device_detail()

        self.ui.recipeCombo.addItems(self.cfg_mgr.list_model_codes())
        if self.ui.recipeCombo.findText("16MP2-24V") >= 0:
            self.ui.recipeCombo.setCurrentText("16MP2-24V")
        self.ui.recipeCombo.currentIndexChanged.connect(self._show_recipe)
        self.ui.startButton.clicked.connect(self.start_acquisition)
        self.ui.stopButton.clicked.connect(self.stop_acquisition)
        self.ui.saveButton.clicked.connect(self.save_current_frame)
        self._set_badge("未连接", "idle")
        self.ui.messageLabel.setText(self.READY_MESSAGE)
        self._show_recipe()

    def _set_hall_labels(self) -> None:
        channels = (
            LabJackT7Driver.HALL_ANALOG_CHANNELS if self._analog_hall
            else LabJackT7Driver.HALL_DIGITAL_CHANNELS
        )
        labels = (self.ui.hallAChannel, self.ui.hallBChannel, self.ui.hallCChannel)
        for label, phase, channel in zip(labels, "ABC", channels):
            label.setText(f"{phase}  ·  {channel}")
        self.ui.hallCaption.setText("T7 端电压" if self._analog_hall else "三路逻辑电平")

    def _set_default_device_detail(self) -> None:
        connection = str(self.labjack_cfg.get("connection_type", "ETHERNET")).upper()
        ip_address = str(self.labjack_cfg.get("ip_address", "")).strip()
        endpoint = f"{connection} {ip_address}" if connection in ("ETHERNET", "WIFI") else connection
        self.ui.deviceDetail.setText(f"LabJack T7  ·  {endpoint.strip()}")

    def _selected_recipe(self) -> Optional[MotorRecipe]:
        return self.cfg_mgr.get_recipe(self.ui.recipeCombo.currentText())

    @Slot()
    def _show_recipe(self) -> None:
        recipe = self._selected_recipe()
        if recipe is None:
            self.ui.recipeDetail.setText("未找到机型配方")
        else:
            self.ui.recipeDetail.setText(
                f"P={recipe.pole_pairs}  ·  ±{recipe.ain_range_v:g} V  ·  目标 {recipe.target_angle_deg:+.2f}°"
            )
        self._refresh_controls()

    def _refresh_controls(self) -> None:
        busy = self._worker is not None
        self.ui.startButton.setEnabled(
            self.manual_enabled and not self._closing and not busy and self._selected_recipe() is not None
        )
        self.ui.stopButton.setEnabled(not self._closing and busy and not self._stopping)
        self.ui.recipeCombo.setEnabled(not self._closing and not busy and self.ui.recipeCombo.count() > 0)
        self.ui.saveButton.setEnabled(
            not self._closing and self._last_frame is not None and self._save_worker is None
        )

    def _set_badge(self, text: str, state: str) -> None:
        badge = self.ui.connectionBadge
        if badge.property("state") != state:
            badge.setProperty("state", state)
            badge.style().unpolish(badge)
            badge.style().polish(badge)
        badge.setText(text)

    def _set_analysis_note(self, note: str, attention: bool = False) -> None:
        label = self.ui.analysisNote
        if label.property("attention") != attention:
            label.setProperty("attention", attention)
            label.style().unpolish(label)
            label.style().polish(label)
        label.setText(note)
        label.setToolTip(note)

    def _clear_frame(self) -> None:
        self._last_frame = None
        self.plots.reset()
        for label in (
            self.ui.rateValue, self.ui.rpmValue, self.ui.phasorValue, self.ui.deltaValue,
            *self._bemf_values, *self._hall_values,
        ):
            label.setText("—")
        self.ui.frameDetail.setText("等待首帧")
        self._set_analysis_note("等待采集")

    @Slot()
    def start_acquisition(self) -> None:
        self._start_acquisition(single_frame=False)

    def request_single_frame(self) -> None:
        if self._worker is None:
            self._start_acquisition(single_frame=True)

    def _start_acquisition(self, *, single_frame: bool) -> None:
        recipe = self._selected_recipe()
        if not self.manual_enabled or self._worker is not None or recipe is None or self._closing:
            return

        self._acquisition_error = ""
        self._stopping = False
        self._clear_frame()
        self._frame_model = recipe.model_code
        self._set_default_device_detail()
        self._set_badge("连接中", "pending")
        self.ui.messageLabel.setText("正在连接 LabJack T7")
        worker = AcquisitionWorker(self.labjack_cfg, recipe, self, single_frame=single_frame)
        worker.stream_opened.connect(self._on_stream_opened)
        worker.reading_ready.connect(self._on_reading)
        worker.failed.connect(self._on_acquisition_error)
        worker.finished.connect(self._on_acquisition_finished)
        self._worker = worker
        self._refresh_controls()
        worker.start()
        self.activity_changed.emit()

    @Slot(str)
    def _on_stream_opened(self, device: str) -> None:
        if self._stopping:
            return
        self.ui.deviceDetail.setText(f"LabJack {device}")
        self._set_badge("等待数据", "pending")
        self.ui.messageLabel.setText("T7 已连接，等待首帧")

    @Slot(object)
    def _on_reading(self, reading: AcquisitionReading) -> None:
        if self._stopping or self._acquisition_error:
            return
        first_frame = self._last_frame is None
        frame = reading.frame
        self._last_frame = frame
        start_time = frame.timestamp - len(frame.u_a) / frame.sample_rate_hz
        frame.serial_number = self.serial_number if start_time >= self.serial_since else ""
        self.plots.show_frame(frame)
        self.ui.rateValue.setText(f"{frame.sample_rate_hz:,.0f}")
        for label, value in zip(self._bemf_values, reading.bemf_vpp):
            label.setText("—" if value is None else f"{value:.3f} V")

        if self._analog_hall and frame.hall_voltage_v is not None:
            for label, channel in zip(self._hall_values, frame.hall_voltage_v):
                label.setText(f"{channel[-1]:.3f} V" if isfinite(channel[-1]) else "—")
        else:
            for label, channel in zip(self._hall_values, (frame.h_a, frame.h_b, frame.h_c)):
                value = channel[-1]
                label.setText(("高" if value > 0.5 else "低") if isfinite(value) else "—")

        result = reading.result
        angle_valid = result is not None and result.angle_valid
        self.ui.rpmValue.setText(f"{result.rpm_mech:,.0f}" if result is not None else "—")
        self.ui.phasorValue.setText(f"{result.park_angle_deg:+.2f}" if angle_valid else "—")
        self.ui.deltaValue.setText(f"{result.delta_elec_deg:+.2f}" if angle_valid else "—")
        if reading.analysis_note:
            self._set_analysis_note(reading.analysis_note, attention=True)
        elif result is not None:
            self._set_analysis_note(f"测角有效 · 电频率 {result.elec_freq_hz:.1f} Hz")
        timestamp = datetime.fromtimestamp(frame.timestamp).strftime("%H:%M:%S")
        duration_ms = len(frame.u_a) * 1000.0 / frame.sample_rate_hz
        self.ui.frameDetail.setText(
            f"{self._frame_model}  ·  {timestamp}  ·  {duration_ms:.0f} ms  ·  丢扫 {frame.dropped_scans}"
            f"  ·  {frame.bemf_angle_reference.label}基准"
        )
        if first_frame:
            self._set_badge("采集中", "live")
            self.ui.messageLabel.setText("实时显示最近一帧")
            self._refresh_controls()
        self.reading_ready.emit(reading)

    @Slot()
    def stop_acquisition(self) -> None:
        if self._worker is None or self._stopping:
            return
        self._stopping = True
        self._worker.stop()
        self._set_badge("停止中", "pending")
        self.ui.messageLabel.setText("正在结束采集并断开 T7")
        self._refresh_controls()

    @Slot(str)
    def _on_acquisition_error(self, message: str) -> None:
        self._acquisition_error = message
        self._set_badge("采集故障", "error")
        if self._last_frame is not None:
            message = f"{message} · 保留最后一帧"
        self.ui.messageLabel.setText(message)

    @Slot()
    def _on_acquisition_finished(self) -> None:
        worker = self._worker
        self._worker = None
        if worker is not None:
            worker.deleteLater()
        self._stopping = False
        if not self._acquisition_error:
            self._set_badge("已停止", "idle")
            message = "已停止采集 · 保留最后一帧" if self._last_frame is not None else "已停止采集"
            self.ui.messageLabel.setText(message)
        self._refresh_controls()
        self.acquisition_finished.emit()
        self.activity_changed.emit()

    @Slot()
    def save_current_frame(self) -> None:
        if self._last_frame is None or self._save_worker is not None or self._closing:
            return

        frame, model_code = self._last_frame, self._frame_model
        directory = self.base_dir / "exports"
        try:
            directory.mkdir(parents=True, exist_ok=True)
        except OSError as error:
            self.ui.messageLabel.setText(f"无法打开导出目录 · {error}")
            return

        filename = waveform_export_filename(frame, model_code)
        dialog = QFileDialog(self, "保存当前实测帧", str(directory), "波形数据 (*.npz)")
        dialog.setAcceptMode(QFileDialog.AcceptMode.AcceptSave)
        dialog.setDefaultSuffix("npz")
        dialog.selectFile(filename)
        if not dialog.exec():
            return
        save_path = Path(dialog.selectedFiles()[0])
        if save_path.suffix.lower() != ".npz":
            self.ui.messageLabel.setText("波形文件请使用 .npz 扩展名")
            return

        worker = WaveformSaveWorker(frame, save_path, model_code, self)
        worker.saved.connect(self._on_waveform_saved)
        worker.failed.connect(self.ui.messageLabel.setText)
        worker.finished.connect(self._on_save_finished)
        self._save_worker = worker
        self.ui.messageLabel.setText("正在保存实测帧")
        self._refresh_controls()
        worker.start()
        self.activity_changed.emit()

    @Slot(str)
    def _on_waveform_saved(self, path: str) -> None:
        self.ui.messageLabel.setText(f"已保存 {Path(path).name}")

    @Slot()
    def _on_save_finished(self) -> None:
        worker = self._save_worker
        self._save_worker = None
        if worker is not None:
            worker.deleteLater()
        self._refresh_controls()
        self.activity_changed.emit()

    @property
    def acquiring(self) -> bool:
        return self._worker is not None

    @property
    def busy(self) -> bool:
        return self._worker is not None or self._save_worker is not None

    @property
    def captured_serial(self) -> str:
        return self._last_frame.serial_number if self._last_frame is not None else ""

    @property
    def captured_model(self) -> str:
        return self._frame_model

    def set_manual_enabled(self, enabled: bool) -> None:
        self.manual_enabled = enabled
        self._refresh_controls()

    def begin_close(self) -> None:
        self._closing = True
        self.stop_acquisition()
        self._refresh_controls()

    def wait_for_io(self) -> None:
        """退出 Qt 事件循环后释放仍在运行的后台任务。"""
        if self._worker is not None:
            self._worker.stop()
            self._worker.wait()
        if self._save_worker is not None:
            self._save_worker.wait()
