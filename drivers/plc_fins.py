"""欧姆龙 NX1P2 的 FINS/UDP DM 区读写。"""

import math
import re
import socket
import struct
from dataclasses import dataclass
from ipaddress import AddressValueError, IPv4Address
from typing import Dict, Optional, Union

from drivers.base_device import BaseDevice, DeviceConnectionError
from models.calibration import MotorRecipe, PlcSnapshot


class FinsProtocolError(DeviceConnectionError):
    """PLC 返回的 FINS 响应无效，或命令执行失败。"""


@dataclass(frozen=True)
class _DmPoint:
    word: int
    bit: Optional[int]
    kind: str

    @property
    def word_count(self) -> int:
        return 2 if self.kind == "real" else 1

    @property
    def data_size(self) -> int:
        return 1 if self.bit is not None else self.word_count * 2

    def encode_address(self) -> bytes:
        area = 0x02 if self.bit is not None else 0x82
        return struct.pack(">BHBH", area, self.word, self.bit or 0, self.word_count)


class FinsPlcDriver(BaseDevice):
    MEMORY_READ = b"\x01\x01"
    MEMORY_WRITE = b"\x01\x02"
    LAST_DM_WORD = 15999
    DM_ADDRESS = re.compile(r"%?D([0-9]+)(?:\.([0-9]{1,2}))?", re.IGNORECASE)
    POINT_TYPES = {
        "plc_step_state": "int",
        "plc_actual_rpm": "real",
        "plc_iter_count": "int",
        "plc_error_code": "uint",
        "pc_heartbeat": "uint",
        "pc_scan_unlocked": "bool",
        "pc_target_rpm": "real",
        "pc_drag_dir": "int",
        "pc_adjust_mech_deg": "real",
        "pc_measure_decision": "int",
    }

    def __init__(self, config: dict):
        self.config = config
        self._socket: Optional[socket.socket] = None
        self._connected = False
        self._service_id = 0
        self._heartbeat = 0
        self._points: Dict[str, _DmPoint] = {}

    @property
    def is_connected(self) -> bool:
        return self._connected

    def connect(self) -> None:
        if self._socket is not None:
            return
        if self.config.get("transport") != "udp":
            raise DeviceConnectionError("PLC transport 须为 udp")

        self._points = self._parse_points()
        self._source_node = self._int_setting("source_node", "PC FINS 节点号", 1, 254)
        self._destination_node = self._int_setting("destination_node", "PLC FINS 节点号", 1, 254)
        order = self.config.get("real_word_order")
        if order not in ("low_high", "high_low"):
            raise DeviceConnectionError("PLC REAL 字序须为 low_high 或 high_low")
        self._low_word_first = order == "low_high"

        try:
            self.ip = str(IPv4Address(str(self.config.get("ip_address", "")).strip()))
        except AddressValueError as error:
            raise DeviceConnectionError("请填写 PLC IPv4 地址") from error
        port = self._int_setting("port", "PLC UDP 端口", 1, 65535)
        local_port = self._int_setting("local_port", "本机 UDP 端口", 0, 65535)
        timeout = self.config.get("timeout_seconds")
        if type(timeout) not in (int, float) or not 0 < timeout < float("inf"):
            raise DeviceConnectionError("PLC 响应超时须为正数，单位为秒")

        udp_socket = None
        try:
            udp_socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            udp_socket.settimeout(timeout)
            if local_port:
                udp_socket.bind(("", local_port))
            udp_socket.connect((self.ip, port))
        except (OSError, OverflowError) as error:
            if udp_socket is not None:
                udp_socket.close()
            raise DeviceConnectionError(f"PLC FINS/UDP 初始化失败（{error}）") from error
        self._socket = udp_socket

    def disconnect(self) -> None:
        udp_socket = self._socket
        self._socket = None
        self._connected = False
        if udp_socket is not None:
            udp_socket.close()

    def read_snapshot(self) -> PlcSnapshot:
        self.connect()
        try:
            snapshot = PlcSnapshot(
                connected=True,
                step_state=int(self._read_value("plc_step_state")),
                actual_rpm=float(self._read_value("plc_actual_rpm")),
                iter_count=int(self._read_value("plc_iter_count")),
                error_code=int(self._read_value("plc_error_code")),
                scan_unlocked=bool(self._read_value("pc_scan_unlocked")),
                mode_label=f"NX1P2 ({self.ip})",
            )
        except DeviceConnectionError:
            self.disconnect()
            raise
        self._connected = True
        return snapshot

    def send_heartbeat_and_recipe(self, scan_unlocked: bool, recipe: MotorRecipe) -> None:
        if not self.is_connected:
            return
        if not scan_unlocked:
            self._write_value("pc_scan_unlocked", False)
        self._heartbeat = (self._heartbeat + 1) % 65535
        self._write_value("pc_heartbeat", self._heartbeat)
        self._write_value("pc_target_rpm", recipe.servo_target_rpm)
        self._write_value("pc_drag_dir", recipe.calib_direction)
        if scan_unlocked:
            self._write_value("pc_scan_unlocked", True)

    def send_decision(self, decision_code: int, adjust_mech_deg: float = 0.0) -> None:
        if not self.is_connected:
            raise DeviceConnectionError("PLC FINS/UDP 未连接")
        self._write_value("pc_adjust_mech_deg", adjust_mech_deg)
        self._write_value("pc_measure_decision", decision_code)

    def _read_value(self, name: str) -> Union[int, float, bool]:
        point = self._points[name]
        data = self._exchange(self.MEMORY_READ, point.encode_address(), point.data_size)
        if point.kind == "real":
            value, = struct.unpack(">f", self._ordered_real_bytes(data))
            if not math.isfinite(value):
                raise FinsProtocolError(f"PLC {name} 返回了无效 REAL")
            return value
        value = int.from_bytes(data, "big", signed=point.kind == "int")
        if point.kind == "bool":
            if value not in (0, 1):
                raise FinsProtocolError(f"PLC {name} 返回了无效 BOOL")
            return bool(value)
        return value

    def _write_value(self, name: str, value: Union[int, float, bool]) -> None:
        point = self._points[name]
        if point.kind == "real":
            if not math.isfinite(value):
                raise DeviceConnectionError(f"PLC {name} 的 REAL 值必须有限")
            data = self._ordered_real_bytes(struct.pack(">f", value))
        else:
            data = int(value).to_bytes(point.data_size, "big", signed=point.kind == "int")
        self._exchange(self.MEMORY_WRITE, point.encode_address() + data, 0)

    def _ordered_real_bytes(self, data: bytes) -> bytes:
        return data[2:] + data[:2] if self._low_word_first else data

    def _exchange(self, command: bytes, payload: bytes, data_size: int) -> bytes:
        udp_socket = self._socket
        if udp_socket is None:
            raise DeviceConnectionError("PLC UDP 套接字未建立")
        self._service_id = self._service_id % 255 + 1
        header = bytes(
            (0x80, 0, 2, 0, self._destination_node, 0, 0, self._source_node, 0, self._service_id)
        )
        try:
            udp_socket.send(header + command + payload)
            response = udp_socket.recv(4096)
            if len(response) < 14:
                raise FinsProtocolError("PLC 返回的 FINS 帧过短")
            if (
                response[0] & 0xC0 != 0xC0
                or response[9] != self._service_id
                or response[10:12] != command
            ):
                raise FinsProtocolError("PLC 返回的 FINS 帧与请求不匹配")
            end_code = int.from_bytes(response[12:14], "big")
            if end_code:
                raise FinsProtocolError(f"PLC FINS 结束码 0x{end_code:04X}")
            if len(response) != 14 + data_size:
                raise FinsProtocolError("PLC FINS 响应数据长度错误")
            return response[14:]
        except socket.timeout as error:
            self.disconnect()
            raise DeviceConnectionError("PLC FINS/UDP 响应超时") from error
        except OSError as error:
            self.disconnect()
            raise DeviceConnectionError(f"PLC FINS/UDP 通讯失败（{error}）") from error
        except FinsProtocolError:
            self.disconnect()
            raise

    def _parse_points(self) -> Dict[str, _DmPoint]:
        addresses = self.config.get("addresses", {})
        if not isinstance(addresses, dict):
            raise DeviceConnectionError("PLC FINS 点表 addresses 须为 JSON 对象")
        missing = [name for name in self.POINT_TYPES if not addresses.get(name)]
        if missing:
            raise DeviceConnectionError(f"请填写 PLC FINS 点位：{', '.join(missing)}")

        points = {}
        occupied_words = {}
        for name, kind in self.POINT_TYPES.items():
            match = self.DM_ADDRESS.fullmatch(str(addresses[name]).strip())
            if match is None:
                raise DeviceConnectionError(f"PLC 点位 {name} 须为 DM 地址，例如 D100")
            word, bit_text = match.groups()
            bit = int(bit_text) if bit_text is not None else None
            if bit is not None and (kind != "bool" or bit > 15):
                raise DeviceConnectionError(f"PLC 点位 {name} 的 DM 位地址无效")
            point = _DmPoint(int(word), bit, kind)
            last_word = point.word + point.word_count - 1
            if last_word > self.LAST_DM_WORD:
                raise DeviceConnectionError(f"PLC 点位 {name} 超出 NX1P2 DM 范围")
            for address in range(point.word, last_word + 1):
                if address in occupied_words:
                    other = occupied_words[address]
                    raise DeviceConnectionError(f"PLC 点位 {other} 与 {name} 在 D{address} 重叠")
                occupied_words[address] = name
            points[name] = point
        return points

    def _int_setting(self, key: str, label: str, minimum: int, maximum: int) -> int:
        value = self.config.get(key)
        if type(value) is not int or not minimum <= value <= maximum:
            raise DeviceConnectionError(f"{label}须为 {minimum}–{maximum} 之间的整数")
        return value
