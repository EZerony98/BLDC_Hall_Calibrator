"""欧姆龙 NX1P2 的 FINS/UDP DM 区读写。"""

import math
import re
import socket
import struct
from dataclasses import dataclass
from ipaddress import AddressValueError, IPv4Address
from typing import Callable, Dict, Optional, Union

from drivers.base_device import BaseDevice, DeviceConnectionError
from models.calibration import MANUAL_SERVO_MAX_ANGLE_DEG, ManualAction, MotorRecipe, PlcMode, PlcSnapshot, PlcStatus


class FinsProtocolError(DeviceConnectionError):
    """PLC 返回的 FINS 响应无效，或命令执行失败。"""


@dataclass(frozen=True)
class _DmPoint:
    word: int
    kind: str

    @property
    def word_count(self) -> int:
        return 2 if self.kind == "real" else 1


class FinsPlcDriver(BaseDevice):
    MEMORY_READ = b"\x01\x01"
    MEMORY_WRITE = b"\x01\x02"
    LAST_DM_WORD = 15999
    DM_ADDRESS = re.compile(r"%?D([0-9]+)(?:\s*[-–—]\s*%?D?([0-9]+))?", re.IGNORECASE)
    MODE_FEEDBACK = {0: PlcMode.DISABLED, 1: PlcMode.MANUAL, 2: PlcMode.AUTO}
    POINT_TYPES = {
        "plc_step_state": "int",
        "plc_actual_rpm": "real",
        "plc_iter_count": "int",
        "plc_error_code": "uint",
        "plc_mode": "int",
        "plc_status_word": "uint",
        "plc_auto_start_ack_seq": "uint",
        "plc_measure_req_seq": "uint",
        "plc_measure_ack_seq": "uint",
        "pc_heartbeat": "uint",
        "pc_auto_start_seq": "uint",
        "pc_auto_stop_req": "uint",
        "pc_target_rpm": "real",
        "pc_drag_dir": "int",
        "pc_adjust_mech_deg": "real",
        "pc_measure_decision": "int",
        "pc_measure_result_seq": "uint",
        "pc_mode_request": "int",
        **{action.value: "uint" for action in ManualAction},
        "pc_manual_mech_deg": "real",
        "pc_manual_cmd_seq": "uint",
        "plc_manual_ack_seq": "uint",
        "plc_manual_cmd_status": "uint",
    }
    MANUAL_POINTS = {
        *(action.value for action in ManualAction if action is not ManualAction.SERVO_INDEX),
        "pc_manual_cmd_seq", "plc_manual_ack_seq",
    }
    MANUAL_INDEX_POINTS = {ManualAction.SERVO_INDEX.value, "pc_manual_mech_deg"}
    OPTIONAL_POINTS = {"plc_error_code", "pc_mode_request", "plc_manual_cmd_status"} | MANUAL_POINTS | MANUAL_INDEX_POINTS
    SNAPSHOT_FIELDS = {
        "plc_step_state": "step_state",
        "plc_actual_rpm": "actual_rpm",
        "plc_iter_count": "iter_count",
        "plc_error_code": "error_code",
        "plc_mode": "mode",
        "plc_status_word": "status_word",
        "pc_heartbeat": "heartbeat",
        "pc_auto_start_seq": "auto_start_seq",
        "plc_auto_start_ack_seq": "auto_start_ack_seq",
        "pc_auto_stop_req": "auto_stop_req",
        "plc_measure_req_seq": "measure_req_seq",
        "pc_measure_result_seq": "measure_result_seq",
        "plc_measure_ack_seq": "measure_ack_seq",
        "pc_manual_cmd_seq": "manual_cmd_seq",
        "plc_manual_ack_seq": "manual_ack_seq",
        "plc_manual_cmd_status": "manual_cmd_status",
        "pc_mode_request": "mode_request",
    }

    def __init__(self, config: dict, trace: Optional[Callable[[str, str, bool], None]] = None):
        self.config = config
        self._trace = trace
        self._socket: Optional[socket.socket] = None
        self._connected = False
        self._service_id = 0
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
            source_ip = udp_socket.getsockname()[0] if self.config.get("source_node") is None else None
            self._source_node = self._node_setting("source_node", "本机", source_ip)
            self._destination_node = self._node_setting("destination_node", "PLC", self.ip)
        except DeviceConnectionError:
            udp_socket.close()
            raise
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
            values = self._read_snapshot_fields()
        except DeviceConnectionError:
            self.disconnect()
            raise
        self._connected = True
        values["status_word"] = PlcStatus(values["status_word"])
        values["mode"] = self.MODE_FEEDBACK.get(values["mode"], values["mode"])
        return PlcSnapshot(connected=True, mode_label=f"NX1P2 ({self.ip})", **values)

    def send_heartbeat(self, previous: int) -> None:
        self._write_values({"pc_heartbeat": (previous + 1) & 0xFFFF}, routine=True)

    def start_auto(self, sequence: int, recipe: MotorRecipe) -> None:
        self._write_recipe(recipe)
        self._write_values({"pc_auto_start_seq": sequence})

    def stop_auto(self, requested: bool) -> None:
        self._write_values({"pc_auto_stop_req": int(requested)})

    def send_decision(self, sequence: int, decision_code: int, adjust_mech_deg: float) -> None:
        self._write_values({"pc_adjust_mech_deg": adjust_mech_deg, "pc_measure_decision": decision_code})
        self._write_values({"pc_measure_result_seq": sequence})

    def request_mode(self, mode: PlcMode) -> None:
        self._write_values({"pc_mode_request": mode})

    def send_manual(
        self, action: ManualAction, command: int, sequence: int, recipe: MotorRecipe,
        *, angle_deg: Optional[float] = None,
    ) -> None:
        if not self.MANUAL_POINTS.issubset(self._points):
            raise ValueError("请配置手动动作的现场 DM 地址")
        index_enabled = self.config.get("manual_mech_enabled") is True
        index_ready = index_enabled and self.MANUAL_INDEX_POINTS.issubset(self._points)
        if action is ManualAction.SERVO_INDEX:
            if not index_enabled:
                raise ValueError("PLC 转角程序更新后请启用 manual_mech_enabled")
            if not index_ready:
                raise ValueError("请配置手动伺服转角命令和角度的现场 DM 地址")
            if command != 1 or angle_deg is None or not 0 < abs(angle_deg) <= MANUAL_SERVO_MAX_ANGLE_DEG:
                raise ValueError("手动伺服转角须为非零的相对机械角，范围 ±360°")
            self._write_values({"pc_manual_mech_deg": angle_deg})
        if action is ManualAction.DRAG and command == 1:
            self._write_recipe(recipe)
        self._write_values({item.value: command if item is action else 0 for item in ManualAction
                            if item is not ManualAction.SERVO_INDEX or index_ready})
        self._write_values({"pc_manual_cmd_seq": sequence})

    def _write_recipe(self, recipe: MotorRecipe) -> None:
        direction = recipe.drag_direction_command
        if type(direction) is not int or direction not in (-1, 1):
            raise ValueError("配方的 PLC 反拖方向须为 1 或 -1")
        if not math.isfinite(recipe.servo_target_rpm) or recipe.servo_target_rpm <= 0:
            raise ValueError("配方的反拖目标转速须为正数")
        self._write_values({"pc_target_rpm": recipe.servo_target_rpm, "pc_drag_dir": direction})

    def _read_snapshot_fields(self) -> dict:
        manual_mapped = self.MANUAL_POINTS.issubset(self._points)
        fields = [name for name in self.SNAPSHOT_FIELDS if name in self._points
                  and (manual_mapped or name not in self.MANUAL_POINTS)]
        fields.sort(key=lambda name: self._points[name].word)
        result = {}
        while fields:
            start = self._points[fields[0]].word
            # 将同一区段内的 PLC 状态和握手字放在一次 DM 读取中。
            batch = [name for name in fields if self._points[name].word - start < 48]
            last = self._points[batch[-1]]
            count = last.word + last.word_count - start
            data = self._exchange(self.MEMORY_READ, self._address(start, count), count * 2, routine=True)
            for name in batch:
                point = self._points[name]
                index = (point.word - start) * 2
                result[self.SNAPSHOT_FIELDS[name]] = self._decode(name, point, data[index:index + point.word_count * 2])
            fields = fields[len(batch):]
        return result

    def _decode(self, name: str, point: _DmPoint, data: bytes) -> Union[int, float]:
        if point.kind == "real":
            value, = struct.unpack(">f", self._ordered_real_bytes(data))
            if not math.isfinite(value):
                raise FinsProtocolError(f"PLC {name} 返回了无效 REAL")
            return value
        return int.from_bytes(data, "big", signed=point.kind == "int")

    def _encode(self, name: str, point: _DmPoint, value: Union[int, float]) -> bytes:
        if point.kind == "real":
            if not math.isfinite(value):
                raise ValueError(f"PLC {name} 的 REAL 值必须有限")
            return self._ordered_real_bytes(struct.pack(">f", value))
        return int(value).to_bytes(2, "big", signed=point.kind == "int")

    def _write_values(self, values: dict, *, routine: bool = False) -> None:
        if not self.is_connected:
            raise DeviceConnectionError("PLC FINS/UDP 未连接")
        writes = []
        for name, value in values.items():
            point = self._points.get(name)
            if point is None:
                raise ValueError(f"未配置现场 PLC 点位 {name}")
            writes.append((point.word, self._encode(name, point, value)))
        # 同一命令的相邻数据合并写，序号由调用者另发一帧提交。
        start, data = writes[0]
        for word, payload in writes[1:]:
            if word == start + len(data) // 2:
                data += payload
            else:
                self._exchange(self.MEMORY_WRITE, self._address(start, len(data) // 2) + data, 0, routine=routine)
                start, data = word, payload
        self._exchange(self.MEMORY_WRITE, self._address(start, len(data) // 2) + data, 0, routine=routine)

    @staticmethod
    def _address(word: int, count: int) -> bytes:
        return struct.pack(">BHBH", 0x82, word, 0, count)

    def _ordered_real_bytes(self, data: bytes) -> bytes:
        return data[2:] + data[:2] if self._low_word_first else data

    def _exchange(self, command: bytes, payload: bytes, data_size: int, *, routine: bool = False) -> bytes:
        udp_socket = self._socket
        if udp_socket is None:
            raise DeviceConnectionError("PLC UDP 套接字未建立")
        self._service_id = self._service_id % 255 + 1
        header = bytes(
            (0x80, 0, 2, 0, self._destination_node, 0, 0, self._source_node, 0, self._service_id)
        )
        label = ""
        if self._trace is not None:
            _, address, _, count = struct.unpack(">BHBH", payload[:6])
            words = f"D{address}" if count == 1 else f"D{address}–D{address + count - 1}"
            operation = "读" if command == self.MEMORY_READ else "写"
            label = f"FINS {command.hex().upper()} {operation} {words} · SID {self._service_id}"
        try:
            udp_socket.send(header + command + payload)
            if self._trace is not None:
                data = payload[6:]
                self._trace("发送", f"{label} · {data.hex(' ', 2).upper()}" if data else label, routine)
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
            data = response[14:]
            if self._trace is not None:
                receipt = f"{label} · 结束码 0000"
                if data:
                    receipt += f" · {data.hex(' ', 2).upper()}"
                self._trace("接收", receipt, routine)
            return data
        except socket.timeout as error:
            if self._trace is not None:
                self._trace("通讯错误", f"{label} · 等待响应超时", False)
            self.disconnect()
            raise DeviceConnectionError("PLC FINS/UDP 响应超时") from error
        except OSError as error:
            if self._trace is not None:
                self._trace("通讯错误", f"{label} · {error}", False)
            self.disconnect()
            raise DeviceConnectionError(f"PLC FINS/UDP 通讯失败（{error}）") from error
        except FinsProtocolError as error:
            if self._trace is not None:
                self._trace("接收错误", f"{label} · {error}", False)
            self.disconnect()
            raise

    def _parse_points(self) -> Dict[str, _DmPoint]:
        addresses = self.config.get("addresses", {})
        if not isinstance(addresses, dict):
            raise DeviceConnectionError("PLC FINS 点表 addresses 须为 JSON 对象")
        unmapped = (None, "", "\\")
        missing = [name for name in self.POINT_TYPES if name not in self.OPTIONAL_POINTS
                   and addresses.get(name) in unmapped]
        if missing:
            raise DeviceConnectionError(f"请填写 PLC FINS 点位：{', '.join(missing)}")

        points = {}
        occupied_words = {}
        for name, kind in self.POINT_TYPES.items():
            if addresses.get(name) in unmapped:
                continue
            match = self.DM_ADDRESS.fullmatch(str(addresses[name]).strip())
            if match is None:
                raise DeviceConnectionError(f"PLC 点位 {name} 须为 DM 地址，例如 D100")
            word, end_text = match.groups()
            point = _DmPoint(int(word), kind)
            last_word = point.word + point.word_count - 1
            if end_text is not None and int(end_text) != last_word:
                raise DeviceConnectionError(f"PLC 点位 {name} 的 DM 字数须为 {point.word_count}")
            if last_word > self.LAST_DM_WORD:
                raise DeviceConnectionError(f"PLC 点位 {name} 超出 NX1P2 DM 范围")
            for address in range(point.word, last_word + 1):
                if address in occupied_words:
                    other = occupied_words[address]
                    raise DeviceConnectionError(f"PLC 点位 {other} 与 {name} 在 D{address} 重叠")
                occupied_words[address] = name
            points[name] = point
        return points

    def _node_setting(self, key: str, label: str, ip: Optional[str]) -> int:
        if self.config.get(key) is not None:
            return self._int_setting(key, f"{label} FINS 节点号", 1, 254)
        node = int(IPv4Address(ip)) & 0xFF
        if not 1 <= node <= 254:
            raise DeviceConnectionError(f"请填写 {label} FINS 节点号")
        return node

    def _int_setting(self, key: str, label: str, minimum: int, maximum: int) -> int:
        value = self.config.get(key)
        if type(value) is not int or not minimum <= value <= maximum:
            raise DeviceConnectionError(f"{label}须为 {minimum}–{maximum} 之间的整数")
        return value
