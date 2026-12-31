import json
import struct
import unittest
from pathlib import Path
from unittest.mock import patch

from drivers.base_device import DeviceConnectionError
from drivers.plc_fins import FinsPlcDriver, FinsProtocolError
from models.calibration import ManualAction, MotorRecipe, PlcMode, PlcStatus


class FinsPlcDriverTests(unittest.TestCase):
    def setUp(self):
        config_file = Path(__file__).resolve().parents[1] / "config" / "devices.json"
        self.config = json.loads(config_file.read_text(encoding="utf-8"))["omron_plc"]
        self.config.update(ip_address="127.0.0.7", source_node=10, destination_node=7)
        self.driver = FinsPlcDriver(self.config)
        self.addCleanup(self.driver.close)
        self.memory = {}
        self.reject_address = None

    def test_requires_a_complete_nonoverlapping_point_map_before_opening_udp(self):
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            addresses = self.config["addresses"]
            addresses["pc_measure_result_seq"] = None
            with self.assertRaisesRegex(DeviceConnectionError, "pc_measure_result_seq"):
                self.driver.connect()
            addresses["pc_measure_result_seq"] = "D3518"
            with self.assertRaisesRegex(DeviceConnectionError, "D3518.*重叠"):
                self.driver.connect()
            addresses["pc_measure_result_seq"] = "D3515"
            addresses["pc_adjust_mech_deg"] = "%D3517-3519"
            with self.assertRaisesRegex(DeviceConnectionError, "DM 字数须为 2"):
                self.driver.connect()
            socket_factory.assert_not_called()

    def test_reads_snapshot_and_writes_payload_before_sequence(self):
        self.memory.update({
            3502: 65535, 3510: 22, 3511: 22, 3513: 30, 3514: 37, 3515: 36,
            3516: 2, 3520: 35, 3521: 2, 3527: PlcStatus.STABLE_SPEED | PlcStatus.AUTO_RUNNING,
        })
        self.memory[3526], self.memory[3525] = struct.unpack(">HH", struct.pack(">f", -1800.0))
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            udp = self._bind(socket_factory)
            snap = self.driver.read_snapshot()
            udp.send.assert_called_once_with(bytes.fromhex("80 00 02 00 07 00 00 0A 00 01 01 01 82 0D AE 00 00 1D"))
            self.assertEqual((snap.step_state, snap.actual_rpm, snap.iter_count), (30, -1800.0, 2))
            self.assertEqual((snap.auto_start_ack_seq, snap.measure_req_seq, snap.measure_ack_seq), (22, 37, 35))
            self.assertTrue(snap.can_measure)
            self.assertIsNone(snap.error_code)
            self.assertEqual((snap.manual_cmd_seq, snap.manual_ack_seq, snap.mode_request), (0, 0, 0))
            self.assertIsNone(snap.manual_cmd_status)

            udp.send.reset_mock()
            self.driver.send_heartbeat(snap.heartbeat)
            self.driver.start_auto(23, MotorRecipe(calib_direction=-1, plc_drag_direction=1))
            self.driver.send_decision(37, 1, -2.5)
            self.driver.stop_auto(True)
            self.assertEqual(self._writes(udp), [
                (3502, (0,)), (3522, (0, 0x44E1, 1)), (3510, (23,)),
                (3517, (0, 0xC020, 1)), (3515, (37,)), (3512, (1,)),
            ])

    def test_actual_mode_uses_the_plc_feedback_codes(self):
        self.memory[3527] = PlcStatus.ZERO_SPEED | PlcStatus.START_READY
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            self._bind(socket_factory)
            for code, mode in ((0, PlcMode.DISABLED), (1, PlcMode.MANUAL), (2, PlcMode.AUTO)):
                with self.subTest(code=code):
                    self.memory[3521] = code
                    snap = self.driver.read_snapshot()
                    self.assertIs(snap.mode, mode)
                    self.assertEqual(snap.can_start, mode is PlcMode.AUTO)

    def test_rejects_error_reply_without_committing_result_sequence(self):
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            udp = self._bind(socket_factory)
            self.driver.read_snapshot()
            udp.send.reset_mock()
            self.reject_address = 3517
            with self.assertRaisesRegex(FinsProtocolError, "0x1103"):
                self.driver.send_decision(129, 1, -2.5)
            self.assertEqual(self._writes(udp), [(3517, (0, 0xC020, 1))])
            udp.close.assert_called_once()
            self.assertFalse(self.driver.is_connected)

    def test_manual_requires_optional_mapping_and_sends_one_nonzero_command(self):
        self.config["manual_mech_enabled"] = False
        self.config["addresses"]["pc_manual_drag_cmd"] = None
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            udp = self._bind(socket_factory)
            self.driver.read_snapshot()
            with self.assertRaisesRegex(ValueError, "现场 DM"):
                self.driver.send_manual(ManualAction.MAGNET_CLAMP, 1, 51, MotorRecipe())
            self.assertEqual(self._writes(udp), [])
            self.driver.disconnect()

            for index, name in enumerate((
                "pc_manual_drag_cmd", "pc_manual_motor_clamp_cmd", "pc_manual_magnet_clamp_cmd",
                "pc_manual_cmd_seq", "plc_manual_ack_seq",
                "plc_manual_cmd_status", "pc_mode_request", "plc_error_code",
            )):
                self.config["addresses"][name] = f"D{3600 + index}"
            self.memory.update({3603: 50, 3604: 49, 3605: 2})
            snap = self.driver.read_snapshot()
            self.assertEqual((snap.manual_cmd_seq, snap.manual_ack_seq, snap.manual_cmd_status), (50, 49, 2))
            self.driver.send_manual(ManualAction.MAGNET_CLAMP, 1, 51, MotorRecipe())
            self.driver.request_mode(PlcMode.MANUAL)
            self.assertEqual(self._writes(udp), [(3600, (0, 0, 1)), (3603, (51,)), (3606, (1,))])

    def test_manual_index_waits_until_plc_upgrade_is_enabled(self):
        self.config["manual_mech_enabled"] = False
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            udp = self._bind(socket_factory)
            self.driver.read_snapshot()
            with self.assertRaisesRegex(ValueError, "manual_mech_enabled"):
                self.driver.send_manual(ManualAction.SERVO_INDEX, 1, 51, MotorRecipe(), angle_deg=-2.5)
            self.assertEqual(self._writes(udp), [])
            self.driver.send_manual(ManualAction.MOTOR_CLAMP, 1, 51, MotorRecipe())
            self.assertEqual(self._writes(udp), [(3531, (0, 1, 0)), (3529, (51,))])

    def test_manual_index_sends_signed_real_then_trigger_and_commits_once(self):
        self.config["manual_mech_enabled"] = True
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            udp = self._bind(socket_factory)
            self.driver.read_snapshot()
            for invalid in (0.0, 360.001, -360.001, float("nan")):
                with self.subTest(angle=invalid), self.assertRaisesRegex(ValueError, "相对机械角"):
                    self.driver.send_manual(ManualAction.SERVO_INDEX, 1, 51, MotorRecipe(), angle_deg=invalid)
            self.assertEqual(self._writes(udp), [])

            self.driver.send_manual(ManualAction.SERVO_INDEX, 1, 51, MotorRecipe(), angle_deg=2.5)
            self.driver.send_manual(ManualAction.SERVO_INDEX, 1, 52, MotorRecipe(), angle_deg=-2.125)
            self.driver.send_manual(ManualAction.MOTOR_CLAMP, 1, 53, MotorRecipe())
            self.assertEqual(self._writes(udp), [
                (3536, (0, 0x4020)), (3531, (0, 0, 0)), (3535, (1,)), (3529, (51,)),
                (3536, (0, 0xC008)), (3531, (0, 0, 0)), (3535, (1,)), (3529, (52,)),
                (3531, (0, 1, 0)), (3535, (0,)), (3529, (53,)),
            ])

    def test_defaults_to_ipv4_host_octets_when_nodes_are_unspecified(self):
        self.config.update(source_node=None, destination_node=None)
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            udp = self._bind(socket_factory)
            udp.getsockname.return_value = ("127.0.0.10", 12345)
            self.driver.read_snapshot()
            header = udp.send.call_args.args[0][:10]
            self.assertEqual((header[4], header[7]), (7, 10))

    def _bind(self, factory):
        udp = factory.return_value

        def receive(_):
            frame = udp.send.call_args.args[0]
            area, address, bit, count = struct.unpack(">BHBH", frame[12:18])
            self.assertEqual((area, bit), (0x82, 0))
            if frame[11] == 1:
                data = struct.pack(f">{count}H", *(self.memory.get(address + i, 0) for i in range(count)))
                return self._response(frame, data=data)
            if address == self.reject_address:
                return self._response(frame, end_code=b"\x11\x03")
            words = struct.unpack(f">{count}H", frame[18:])
            self.memory.update({address + index: value for index, value in enumerate(words)})
            return self._response(frame)

        udp.recv.side_effect = receive
        return udp

    @staticmethod
    def _writes(udp):
        result = []
        for call in udp.send.call_args_list:
            frame = call.args[0]
            if frame[10:12] == b"\x01\x02":
                _, address, _, count = struct.unpack(">BHBH", frame[12:18])
                result.append((address, struct.unpack(f">{count}H", frame[18:])))
        return result

    @staticmethod
    def _response(frame, data=b"", end_code=b"\x00\x00"):
        header = b"\xC0\x00\x02" + frame[6:9] + frame[3:6] + frame[9:10]
        return header + frame[10:12] + end_code + data
