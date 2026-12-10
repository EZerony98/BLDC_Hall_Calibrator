# -*- coding: utf-8 -*-
"""LabJack T7/T7-Pro 反电势与霍尔连续采集。"""

import math
import time
from typing import Optional

import numpy as np

from drivers.base_device import BaseDevice, DeviceConnectionError
from models.calibration import BemfAngleReference, MotorRecipe, WaveformFrame


class LabJackT7Driver(BaseDevice):
    BEMF_CHANNELS = ("AIN0", "AIN1", "AIN2")
    HALL_DIGITAL_CHANNELS = ("FIO0", "FIO1", "FIO2")
    HALL_ANALOG_CHANNELS = ("AIN3", "AIN4", "AIN5")
    DUMMY_SAMPLE = -9999.0

    def __init__(self, labjack_cfg: dict):
        self.cfg = labjack_cfg
        self.handle: Optional[int] = None
        self.ljm = None
        self.device_info_str = ""
        self.sample_rate_hz = 0.0
        self._streaming = False
        self._scan_channels = 0
        self._hall_mode = str(self.cfg.get("hall_input_mode", "FIO")).strip().upper()
        self._hall_threshold = float(self.cfg.get("hall_threshold_v", 2.0))
        self._angle_reference = BemfAngleReference.INPUT_CHANNELS

    @property
    def is_connected(self) -> bool:
        return self.handle is not None

    def connect(self) -> str:
        if self.is_connected:
            return self.device_info_str
        try:
            from labjack import ljm
        except (ImportError, OSError) as error:
            raise DeviceConnectionError("请检查 LabJack LJM 系统驱动和 labjack-ljm Python 包") from error

        self.ljm = ljm
        conn_type = str(self.cfg.get("connection_type", "ETHERNET")).strip().upper()
        ip_addr = str(self.cfg.get("ip_address", "")).strip()
        identifier = (ip_addr or "ANY") if conn_type in ("ETHERNET", "WIFI") else "ANY"

        try:
            self.handle = ljm.openS("T7", conn_type, identifier)
        except Exception as direct_error:
            if conn_type != "ETHERNET" or not self.cfg.get("fallback_usb", True):
                raise DeviceConnectionError(
                    f"T7 连接失败（{conn_type} {identifier}） {direct_error}"
                ) from direct_error
            try:
                self.handle = ljm.openS("T7", "USB", "ANY")
            except Exception as usb_error:
                raise DeviceConnectionError(
                    f"T7 以太网 {identifier} 及 USB 均连接失败。"
                    f"以太网 {direct_error}。USB {usb_error}"
                ) from usb_error
            conn_type = "USB"

        try:
            _, _, serial_no, ip_number, _, _ = ljm.getHandleInfo(self.handle)
            endpoint = "USB" if conn_type == "USB" else ljm.numberToIP(ip_number)
        except Exception:
            self.disconnect()
            raise
        self.device_info_str = f"T7 SN {serial_no} · {endpoint}"
        return self.device_info_str

    def start_stream(self, recipe: MotorRecipe) -> None:
        if self._streaming:
            raise DeviceConnectionError("T7 流采集已启动")
        if self._hall_mode not in ("FIO", "AIN"):
            raise ValueError("霍尔通道模式须为 FIO 或 AIN")

        scan_rate = float(self.cfg.get("scan_rate_hz", 20000.0))
        duration_s = float(self.cfg.get("capture_duration_s", 0.35))
        if not math.isfinite(scan_rate) or scan_rate <= 0:
            raise ValueError("T7 扫描率须为正数")
        if not math.isfinite(duration_s) or duration_s <= 0:
            raise ValueError("T7 单帧时长须为正数")
        self._angle_reference = recipe.bemf_angle_reference or BemfAngleReference(
            self.cfg.get("bemf_angle_reference", BemfAngleReference.INPUT_CHANNELS)
        )

        self.connect()
        ljm, handle = self.ljm, self.handle
        names = [
            *(f"{channel}_RANGE" for channel in self.BEMF_CHANNELS),
            "AIN_ALL_NEGATIVE_CH",
            "STREAM_RESOLUTION_INDEX",
            "STREAM_SETTLING_US",
            "STREAM_TRIGGER_INDEX",
            "STREAM_CLOCK_SOURCE",
            "STREAM_NUM_SCANS",
        ]
        values = [float(recipe.ain_range_v)] * 3 + [199, 1, 0, 0, 0, 0]
        scan_names = list(self.BEMF_CHANNELS)
        if self._hall_mode == "AIN":
            names += [f"{channel}_RANGE" for channel in self.HALL_ANALOG_CHANNELS]
            values += [10.0, 10.0, 10.0]
            scan_names.extend(self.HALL_ANALOG_CHANNELS)
            scan_rate = min(scan_rate, 14000.0)
        else:
            # 逐线读取会将三路 FIO 设为输入。
            ljm.eReadNames(handle, len(self.HALL_DIGITAL_CHANNELS), list(self.HALL_DIGITAL_CHANNELS))
            scan_names.append("FIO_STATE")

        ljm.eWriteNames(handle, len(names), names, values)
        self._scan_channels = len(scan_names)
        scan_list, _ = ljm.namesToAddresses(self._scan_channels, scan_names)
        scans_per_read = max(256, int(scan_rate * duration_s))
        timeout_ms = max(1500, math.ceil(1000 * scans_per_read / scan_rate) + 1200)
        ljm.writeLibraryConfigS("LJM_STREAM_RECEIVE_TIMEOUT_MS", timeout_ms)
        self.sample_rate_hz = float(
            ljm.eStreamStart(handle, scans_per_read, self._scan_channels, scan_list, scan_rate)
        )
        self._streaming = True
        if not math.isfinite(self.sample_rate_hz) or self.sample_rate_hz <= 0:
            raise DeviceConnectionError("T7 返回了无效的实际扫描率")

    def read_frame(self) -> WaveformFrame:
        if not self._streaming:
            raise DeviceConnectionError("T7 流采集尚未启动")
        samples, _, _ = self.ljm.eStreamRead(self.handle)
        if not len(samples) or len(samples) % self._scan_channels:
            raise DeviceConnectionError("T7 返回了不完整的扫描数据")

        scans = np.array(samples, dtype=np.float64).reshape(-1, self._scan_channels)
        valid = np.all(np.isfinite(scans) & (scans != self.DUMMY_SAMPLE), axis=1)
        hall_voltage = None
        if self._hall_mode == "AIN":
            hall = (scans[:, 3:] > self._hall_threshold).astype(float)
            hall_voltage = (scans[:, 3], scans[:, 4], scans[:, 5])
        else:
            fio = scans[:, 3]
            valid &= (fio >= 0) & (fio <= 65535) & (fio == np.floor(fio))
            words = fio[valid].astype(np.uint16)
            hall = np.full((len(scans), 3), np.nan)
            hall[valid] = (words[:, None] >> np.arange(3)) & 1

        scans[~valid] = np.nan
        hall[~valid] = np.nan
        return WaveformFrame(
            u_a=scans[:, 0],
            u_b=scans[:, 1],
            u_c=scans[:, 2],
            h_a=hall[:, 0],
            h_b=hall[:, 1],
            h_c=hall[:, 2],
            sample_rate_hz=self.sample_rate_hz,
            timestamp=time.time(),
            source_label=self.device_info_str,
            dropped_scans=int(np.count_nonzero(~valid)),
            hall_voltage_v=hall_voltage,
            bemf_angle_reference=self._angle_reference,
        )

    def disconnect(self) -> None:
        handle, streaming = self.handle, self._streaming
        self.handle = None
        self._streaming = False
        self.sample_rate_hz = 0.0
        if handle is None:
            return
        try:
            if streaming:
                self.ljm.eStreamStop(handle)
        finally:
            try:
                self.ljm.close(handle)
            finally:
                self.device_info_str = ""
