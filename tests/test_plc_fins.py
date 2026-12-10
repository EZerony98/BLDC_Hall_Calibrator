import struct
import unittest
from unittest.mock import patch

from drivers.base_device import DeviceConnectionError
from drivers.plc_fins import FinsPlcDriver, FinsProtocolError
from models.calibration import MotorRecipe


class FinsPlcDriverTests(unittest.TestCase):
    def setUp(self):
        self.config = {
            "transport": "udp",
            "ip_address": "127.0.0.1",
            "port": 9600,
            "local_port": 0,
            "timeout_seconds": 0.5,
            "source_node": 10,
            "destination_node": 7,
            "real_word_order": "low_high",
            "addresses": {
                "plc_step_state": "D100",
                "plc_actual_rpm": "%D101",
                "plc_iter_count": "D103",
                "plc_error_code": "D104",
                "pc_heartbeat": "D200",
                "pc_scan_unlocked": "D201.04",
                "pc_target_rpm": "D202",
                "pc_drag_dir": "D204",
                "pc_adjust_mech_deg": "D205",
                "pc_measure_decision": "D207",
            },
        }
        self.driver = FinsPlcDriver(self.config)
        self.addCleanup(self.driver.close)

    def test_requires_a_complete_nonoverlapping_point_map_before_opening_udp(self):
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            self.config["addresses"]["pc_measure_decision"] = None
            with self.assertRaisesRegex(DeviceConnectionError, "pc_measure_decision"):
                self.driver.connect()
            self.config["addresses"]["pc_measure_decision"] = "D206"
            with self.assertRaisesRegex(DeviceConnectionError, "D206.*重叠"):
                self.driver.connect()
            socket_factory.assert_not_called()

    def test_reads_snapshot_and_writes_recipe_and_decision_in_order(self):
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            udp = socket_factory.return_value
            rpm = struct.pack(">f", -1800.0)
            replies = iter((b"\x00\x1e", rpm[2:] + rpm[:2], b"\x00\x02", b"\x00\x00", b"\x01"))

            def receive(_):
                frame = udp.send.call_args.args[0]
                suffix = next(replies) if frame[11] == 1 else b""
                return self._response(frame, data=suffix)

            udp.recv.side_effect = receive
            snapshot = self.driver.read_snapshot()
            self.assertEqual((snapshot.step_state, snapshot.actual_rpm, snapshot.iter_count), (30, -1800.0, 2))
            self.assertTrue(snapshot.scan_unlocked)
            self.driver.send_heartbeat_and_recipe(True, MotorRecipe(calib_direction=-1))
            self.driver.send_decision(1, -2.5)

            requests = [call.args[0] for call in udp.send.call_args_list]
            self.assertEqual(requests[0], bytes.fromhex("80 00 02 00 07 00 00 0A 00 01 01 01 82 00 64 00 00 01"))
            self.assertEqual(requests[4][10:], bytes.fromhex("01 01 02 00 C9 04 00 01"))
            self.assertEqual([frame[10:] for frame in requests[5:]], [
                bytes.fromhex("01 02 82 00 C8 00 00 01 00 01"),
                bytes.fromhex("01 02 82 00 CA 00 00 02 00 00 44 E1"),
                bytes.fromhex("01 02 82 00 CC 00 00 01 FF FF"),
                bytes.fromhex("01 02 02 00 C9 04 00 01 01"),
                bytes.fromhex("01 02 82 00 CD 00 00 02 00 00 C0 20"),
                bytes.fromhex("01 02 82 00 CF 00 00 01 00 01"),
            ])

    def test_rejects_error_reply_and_never_publishes_decision_after_angle_write_fails(self):
        with patch("drivers.plc_fins.socket.socket") as socket_factory:
            udp = socket_factory.return_value
            read_replies = iter((b"\x00\x1e", bytes(4), bytes(2), bytes(2), b"\x00"))

            def receive(_):
                frame = udp.send.call_args.args[0]
                if frame[11] == 1:
                    return self._response(frame, data=next(read_replies))
                return self._response(frame, end_code=b"\x11\x03")

            udp.recv.side_effect = receive
            self.driver.read_snapshot()
            udp.send.reset_mock()
            with self.assertRaisesRegex(FinsProtocolError, "0x1103"):
                self.driver.send_decision(1, -2.5)
            udp.send.assert_called_once()
            udp.close.assert_called_once()
            self.assertFalse(self.driver.is_connected)

    @staticmethod
    def _response(frame, data=b"", end_code=b"\x00\x00"):
        header = b"\xC0\x00\x02" + frame[6:9] + frame[3:6] + frame[9:10]
        return header + frame[10:12] + end_code + data
