from concurrent.futures import Future
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

import numpy as np

from drivers.base_device import DeviceConnectionError
from models.acquisition import AcquisitionReading
from models.calibration import DspResult, ManualAction, MotorRecipe, PlcMode, PlcSnapshot, PlcStatus, PlcStep, WaveformFrame
from services.database import CalibrationDatabase
from services.test_service import MeasureDecision
from workers.station_controller import StationCoordinatorWorker


class StationHandshakeTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        base = Path(directory.name)
        self.db = CalibrationDatabase(base / "calibrator.db")
        self.worker = StationCoordinatorWorker(base, {"labjack": {}, "omron_plc": {"enabled": True}}, self.db)
        self.plc = self.worker.plc = Mock(is_connected=True)
        self.capture_pool = Mock()
        self.captures = []
        self.capture_pool.submit.side_effect = self._capture
        self.recipe = MotorRecipe()
        self.idle = PlcSnapshot(
            connected=True, mode=PlcMode.AUTO, status_word=PlcStatus.ZERO_SPEED | PlcStatus.START_READY,
            auto_start_seq=65535, auto_start_ack_seq=1, measure_req_seq=17, measure_ack_seq=17, measure_result_seq=17,
        )
        self.steady = replace(
            self.idle, auto_start_seq=2, auto_start_ack_seq=2, step_state=PlcStep.MEASURE,
            status_word=PlcStatus.AUTO_RUNNING | PlcStatus.DRAG_RUNNING | PlcStatus.STABLE_SPEED,
        )

    def test_start_and_adjust_then_pass_only_once_after_plc_ack_and_return(self):
        self._poll(self.steady)
        self.capture_pool.submit.assert_not_called()
        self._start()
        self._poll(self.idle)
        self._poll(self.steady)
        self.capture_pool.submit.assert_not_called()

        first = replace(self.steady, measure_req_seq=18)
        self._poll(first)
        self._poll(first)
        self.assertEqual(self.plc.send_heartbeat.call_count, 6)
        self.assertEqual(len(self.captures), 1)
        self.plc.send_decision.assert_not_called()
        self.captures[-1].set_result(self._reading(-2.0, False))
        self._poll(first)
        self._poll(first)
        self.assertEqual(self.plc.send_decision.call_count, 1)
        self.assertEqual(self.plc.send_decision.call_args.args[:2], (18, MeasureDecision.ADJUST))
        self.assertGreater(self.plc.send_decision.call_args.args[2], 0.0)
        self.assertEqual(self.db.fetch_recent_records(), [])

        adjusted = replace(first, step_state=PlcStep.ADJUSTING, measure_ack_seq=18, measure_result_seq=18)
        self._poll(adjusted)
        second = replace(first, measure_req_seq=19, measure_ack_seq=18, measure_result_seq=18, iter_count=1)
        self._poll(second)
        self.assertEqual(len(self.captures), 2)
        self.captures[-1].set_result(self._reading(2.02, True))
        self._poll(second)
        self.plc.send_decision.assert_called_with(19, MeasureDecision.PASS, 0.0)
        returning = replace(second, step_state=PlcStep.ADJUSTING, measure_ack_seq=19, measure_result_seq=19)
        self._poll(returning)
        self.assertEqual(self.db.fetch_recent_records(), [])

        ended = replace(returning, step_state=PlcStep.IDLE, status_word=PlcStatus.ZERO_SPEED)
        self._poll(ended)
        self._poll(ended)
        results = self.db.fetch_recent_records()
        self.assertEqual(len(results), 1)
        self.assertEqual((results[0]["motor_barcode"], results[0]["result_status"], results[0]["iter_count"]),
                         ("TEST-SN", "PASS", 1))

    def test_dropped_speed_discards_the_frame_even_if_the_old_request_reappears(self):
        self._start()
        first = replace(self.steady, measure_req_seq=18)
        self._poll(first)
        self._poll(replace(first, status_word=PlcStatus.AUTO_RUNNING))
        self.captures[-1].set_result(self._reading(2.02, True))
        self._poll(first)
        self.plc.send_decision.assert_not_called()
        self._poll(replace(first, measure_req_seq=19))
        self.assertEqual(len(self.captures), 2)

    def test_stop_keeps_heartbeat_and_holds_request_until_zero_and_out_of_auto(self):
        self._start()
        first = replace(self.steady, measure_req_seq=18)
        self._poll(first)
        self.worker.request_auto_stop()
        self._poll(first)
        self.plc.stop_auto.assert_called_once_with(True)
        self.captures[-1].set_result(self._reading(2.02, True))
        self._poll(replace(first, auto_stop_req=1, status_word=PlcStatus.ZERO_SPEED | PlcStatus.AUTO_RUNNING))
        self.plc.stop_auto.assert_called_once_with(True)
        stopped = replace(self.idle, auto_stop_req=1, status_word=PlcStatus.ZERO_SPEED)
        self._poll(stopped)
        self.plc.stop_auto.assert_called_with(False)
        self.plc.send_decision.assert_not_called()
        self.assertEqual(self.plc.send_heartbeat.call_count, 5)
        self.assertEqual(self.db.fetch_recent_records(), [])

    def test_test_timeout_stops_plc_and_discards_a_late_capture(self):
        first = replace(self.steady, measure_req_seq=18)
        with patch("workers.station_controller.time.monotonic", return_value=10.0) as clock:
            self.assertTrue(self.worker.request_start(self.recipe, "TEST-SN", timeout_s=20))
            self._poll(self.idle)
            self._poll(self.steady)
            clock.return_value = 29.9
            self._poll(first)
            self.plc.stop_auto.assert_not_called()

            clock.return_value = 30.0
            self.captures[-1].set_result(self._reading(2.02, True))
            self._poll(first)
            self.plc.stop_auto.assert_called_once_with(True)
            self.assertIn("自动测试超时（20 秒）", self.worker._last_notice)
            stopped = replace(self.idle, auto_stop_req=1, status_word=PlcStatus.ZERO_SPEED)
            self._poll(stopped)

        self.plc.send_decision.assert_not_called()
        self.plc.stop_auto.assert_called_with(False)
        self.assertEqual(self.db.fetch_recent_records(), [])

    def test_link_loss_aborts_local_cycle_and_does_not_replay_start_or_result(self):
        self._start()
        first = replace(self.steady, measure_req_seq=18)
        self._poll(first)
        self.worker._connection_lost(DeviceConnectionError("test link loss"))
        self.plc.is_connected = False
        self.captures[-1].set_result(self._reading(2.02, True))
        self._poll(first)
        self.plc.stop_auto.assert_called_once_with(True)
        self.plc.start_auto.assert_called_once()
        self.plc.send_decision.assert_not_called()

    def test_missing_t7_frame_is_recorded_as_ng_after_confirmation(self):
        self._start()
        snap = replace(self.steady, measure_req_seq=18)
        self._poll(snap)
        self.captures[-1].set_exception(DeviceConnectionError("test T7 failure"))
        self._poll(snap)
        self.plc.send_decision.assert_called_once_with(18, MeasureDecision.NG, 0.0)
        ended = replace(snap, step_state=PlcStep.IDLE, status_word=PlcStatus.ZERO_SPEED, measure_ack_seq=18)
        self._poll(ended)
        results = self.db.fetch_recent_records()
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["result_status"], "NG")
        self.assertIsNone(results[0]["rpm_mech"])
        self.assertIn("T7", results[0]["ng_reason"])

    def test_manual_actions_require_mapped_points_and_leave_fixture_checks_to_plc(self):
        hand = replace(self.idle, mode=PlcMode.MANUAL)
        self.worker.request_manual(ManualAction.DRAG, 1, self.recipe)
        self._poll(hand)
        self.plc.send_manual.assert_not_called()
        hand = replace(hand, manual_cmd_seq=40, manual_ack_seq=41, manual_cmd_status=0, mode_request=0)
        self.worker.request_manual(ManualAction.MOTOR_CLAMP, 2, self.recipe)
        self._poll(replace(hand, status_word=PlcStatus.DRAG_RUNNING, error_code=7))
        self.plc.send_manual.assert_called_once_with(ManualAction.MOTOR_CLAMP, 2, 42, self.recipe)
        hand = replace(hand, manual_cmd_seq=42, manual_ack_seq=42, manual_cmd_status=2)
        self.worker.request_mode(PlcMode.AUTO)
        self._poll(hand)
        self.plc.request_mode.assert_called_once_with(PlcMode.AUTO)
        self._poll(replace(hand, mode=PlcMode.AUTO, mode_request=2))
        self.plc.request_mode.assert_called_with(PlcMode.DISABLED)

    def _start(self):
        self.assertTrue(self.worker.request_start(self.recipe, "TEST-SN"))
        self._poll(self.idle)
        self.plc.start_auto.assert_called_once_with(2, self.recipe)

    def _poll(self, snap):
        self.plc.read_snapshot.return_value = snap
        self.worker._poll(self.capture_pool)

    def _capture(self, *_):
        future = Future()
        future.set_running_or_notify_cancel()
        self.captures.append(future)
        return future

    @staticmethod
    def _reading(angle, passed):
        delta = 2.02 - angle
        result = DspResult(
            direction=1, rpm_mech=1800, elec_freq_hz=30, used_mech_cycles=9, used_elec_cycles=9,
            park_angle_deg=angle, delta_elec_deg=delta, delta_net_mech_deg=delta,
            is_pass=passed, incoming_ok=True, bemf_ok=True, seq_ok=True, duty_ok=True, sym_ok=True,
        )
        frame = WaveformFrame(*(np.zeros(128) for _ in range(6)), sample_rate_hz=20000)
        return AcquisitionReading(frame, (1.0, 1.0, 1.0), result)
