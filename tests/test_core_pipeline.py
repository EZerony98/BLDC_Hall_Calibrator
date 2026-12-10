"""采集解码、波形存盘和 Qt 主窗口的回归测试。"""

from dataclasses import replace
from datetime import datetime
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from PySide6.QtWidgets import QApplication

from drivers.labjack_t7_driver import LabJackT7Driver
from models.calibration import BemfAngleReference, MotorRecipe, WaveformFrame
from services.acquisition_service import analyze_bidirectional_files, analyze_reading
from services.clarke_park import wrap_deg
from services.config_service import ENGINEER_PASSWORD_KEY, ConfigAndRecipeManager
from services.recipe_fitter import fit_optimal_target_angle, load_current_test_file
from services.waveform_io import load_waveform_file, save_waveform_npz, waveform_export_filename, write_waveform_npz
from ui.main_window import MainCalibratorWindow


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        self.recipe = MotorRecipe()
        self.ljm = Mock()
        self.ljm.openS.return_value = 12
        self.ljm.getHandleInfo.return_value = (7, 3, 470000000, 0, 502, 1040)
        self.ljm.numberToIP.return_value = "192.168.250.20"
        self.ljm.namesToAddresses.side_effect = lambda count, names: (list(range(count)), [0] * count)
        self.ljm.eStreamStart.return_value = 19800.0
        self.module_patch = patch.dict(sys.modules, {"labjack": SimpleNamespace(ljm=self.ljm)})
        self.module_patch.start()
        self.addCleanup(self.module_patch.stop)

    def test_fio_stream_reads_multiple_frames_and_preserves_skipped_scans(self):
        first = [0.2, -0.3, 0.1, 5, -9999.0, -9999.0, -9999.0, -9999.0]
        second = [0.1, -0.2, 0.1, 2]
        self.ljm.eStreamRead.side_effect = [(first, 0, 0), (second, 0, 0)]
        driver = LabJackT7Driver({"hall_input_mode": "FIO", "fallback_usb": False})
        self.addCleanup(driver.disconnect)
        driver.start_stream(self.recipe)
        frame = driver.read_frame()
        following = driver.read_frame()
        driver.disconnect()

        self.ljm.namesToAddresses.assert_called_once_with(4, ["AIN0", "AIN1", "AIN2", "FIO_STATE"])
        self.ljm.eStreamStart.assert_called_once()
        self.ljm.eStreamStop.assert_called_once_with(12)
        self.ljm.close.assert_called_once_with(12)
        self.assertEqual(frame.sample_rate_hz, 19800.0)
        self.assertEqual(frame.dropped_scans, 1)
        self.assertEqual((frame.h_a[0], frame.h_b[0], frame.h_c[0]), (1, 0, 1))
        self.assertTrue(np.isnan(frame.h_a[1]))
        self.assertTrue(np.isnan(frame.u_a[1]))
        self.assertEqual((following.h_a[0], following.h_b[0], following.h_c[0]), (0, 1, 0))
        result = analyze_reading(frame, self.recipe, {})
        self.assertIs(result.frame, frame)
        self.assertIsNone(result.result)
        self.assertIn("丢扫", result.analysis_note)

    def test_ain_stream_preserves_hall_voltage_and_decoded_level(self):
        values = [0.1, 0.3, -0.4, 3.1, 1.9, 4.8, 0.2, -0.4, 0.2, 1.0, 3.2, 1.8]
        self.ljm.eStreamRead.return_value = (values, 0, 0)
        driver = LabJackT7Driver({
            "hall_input_mode": "AIN", "hall_threshold_v": 2.0,
            "bemf_angle_reference": "ni_line_voltage",
        })
        self.addCleanup(driver.disconnect)
        driver.start_stream(self.recipe)
        frame = driver.read_frame()

        self.ljm.namesToAddresses.assert_called_once_with(
            6, ["AIN0", "AIN1", "AIN2", "AIN3", "AIN4", "AIN5"]
        )
        np.testing.assert_array_equal(frame.h_a, [1, 0])
        np.testing.assert_array_equal(frame.h_b, [0, 1])
        np.testing.assert_array_equal(frame.h_c, [1, 0])
        self.assertIs(frame.bemf_angle_reference, BemfAngleReference.NI_LINE_VOLTAGE)

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "sample.npz"
            write_waveform_npz(frame, path, self.recipe.model_code)
            restored = load_waveform_file(path)
            self.assertEqual(restored.source_label, frame.source_label)
            self.assertEqual(restored.timestamp, frame.timestamp)
            self.assertIs(restored.bemf_angle_reference, frame.bemf_angle_reference)
            np.testing.assert_array_equal(restored.hall_voltage_v[0], [3.1, 1.0])
            np.testing.assert_array_equal(restored.u_a, frame.u_a)

    def test_ni_reference_matches_the_old_difference_channels_in_both_directions(self):
        sample_rate = 20000.0
        sample_angle = 2 * np.pi * 33 * np.arange(7000) / sample_rate
        channel_steps = np.deg2rad([0, -120, -240])[:, None]
        settings = {"inter_channel_delay_us": 0}
        for direction in (1, -1):
            with self.subTest(direction=direction):
                angle = direction * sample_angle + channel_steps
                u, v, w = direction * np.sin(angle)
                expected_angle = self.recipe.target_angle_deg
                hall = (np.sin(angle - np.deg2rad(expected_angle - 150.0)) > 0).astype(float)
                frame = WaveformFrame(u, v, w, *hall, sample_rate_hz=sample_rate)
                original = analyze_reading(frame, self.recipe, settings)
                adjusted = analyze_reading(
                    replace(frame, bemf_angle_reference=BemfAngleReference.NI_LINE_VOLTAGE),
                    self.recipe, settings,
                )
                old_wiring = analyze_reading(
                    replace(frame, u_a=w - u, u_b=u - v, u_c=v - w), self.recipe, settings,
                )

                self.assertIsNotNone(original.result)
                self.assertIsNotNone(adjusted.result)
                self.assertIsNotNone(old_wiring.result)
                self.assertEqual(adjusted.result.direction, direction)
                self.assertAlmostEqual(adjusted.result.park_angle_deg, expected_angle, delta=0.2)
                target_angle = direction * self.recipe.target_angle_deg
                self.assertAlmostEqual(adjusted.result.delta_elec_deg, target_angle - expected_angle, delta=0.2)
                self.assertAlmostEqual(adjusted.result.park_angle_deg, old_wiring.result.park_angle_deg)
                diff = wrap_deg(adjusted.result.park_angle_deg - original.result.park_angle_deg)
                self.assertAlmostEqual(diff, 150.0, places=6)
                self.assertEqual(adjusted.bemf_vpp, original.bemf_vpp)

    def test_stationary_motor_preserves_voltages_without_angle(self):
        samples = np.zeros(128)
        frame = WaveformFrame(samples, samples, samples, samples, samples, samples, 20000.0)
        reading = analyze_reading(frame, self.recipe, {})
        self.assertIsNone(reading.result)
        self.assertEqual(reading.bemf_vpp, (0.0, 0.0, 0.0))
        self.assertIn("未翻转", reading.analysis_note)

    def test_waveform_filenames_use_the_captured_serial(self):
        samples = np.zeros(128)
        frame = WaveformFrame(
            samples, samples, samples, samples, samples, samples, 20000.0,
            timestamp=datetime(2026, 12, 9, 10, 30).timestamp(), serial_number="026/A",
        )
        model = self.recipe.model_code
        self.assertEqual(waveform_export_filename(frame, model), "16MP2-24V_026_A_20261209_103000.npz")
        self.assertIn("_NOSN_", waveform_export_filename(replace(frame, serial_number=""), model))

        with tempfile.TemporaryDirectory() as folder:
            base_dir = Path(folder)
            path = save_waveform_npz(frame, base_dir, frame.serial_number, "RD_MANUAL", model_code=model)
            self.assertTrue(path.name.startswith("RD_MANUAL_16MP2-24V_026_A_"))
            self.assertEqual(load_waveform_file(path).serial_number, "026/A")
            with np.load(path, allow_pickle=False) as saved:
                self.assertEqual(saved["model_code"].item(), model)

            old_path = base_dir / "RD_MANUAL_16MP2-24V_093543.npz"
            write_waveform_npz(frame, old_path, serial_number=model)
            self.assertEqual(load_waveform_file(old_path).serial_number, "")


class ConfigurationTests(unittest.TestCase):
    def test_windows_engineer_password_prefers_the_external_file(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            project = root / "project"
            shutil.copytree(PROJECT_ROOT / "config", project / "config")
            local_app_data = root / "Local App Data"
            password_file = local_app_data / "BLDC_Hall_Calibrator" / ".env"
            config = ConfigAndRecipeManager(project)

            with patch("services.config_service.sys", SimpleNamespace(platform="win32")), \
                    patch.dict(os.environ, {"LOCALAPPDATA": str(local_app_data)}):
                os.environ.pop(ENGINEER_PASSWORD_KEY, None)
                self.assertEqual(config.engineer_password_file(), password_file)
                self.assertEqual(config.engineer_password(), "")

                legacy = os.urandom(16).hex()
                (project / ".env").write_text(f"{ENGINEER_PASSWORD_KEY}={legacy}\n", encoding="utf-8")
                self.assertEqual(config.engineer_password(), legacy)

                inherited = os.urandom(16).hex()
                os.environ[ENGINEER_PASSWORD_KEY] = inherited
                self.assertEqual(config.engineer_password(), inherited)

                external = "研发" + os.urandom(16).hex()
                password_file.parent.mkdir(parents=True)
                password_file.write_bytes(f"{ENGINEER_PASSWORD_KEY}={external}\r\n".encode("utf-8-sig"))
                self.assertEqual(config.engineer_password(), external)


class ApplicationTests(unittest.TestCase):
    def test_main_window_starts_with_no_frames_or_hardware_calls(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            shutil.copytree(PROJECT_ROOT / "config", path / "config")
            window = MainCalibratorWindow(path)
            window.show()
            app.processEvents()
            try:
                self.assertTrue(window.ui.startButton.isEnabled())
                self.assertFalse(window.ui.stopButton.isEnabled())
                self.assertFalse(window.ui.saveButton.isEnabled())
                self.assertEqual(window.ui.connectionBadge.text(), "未连接")
                self.assertFalse(window.capture.acquiring)
                self.assertIsNone(window._plc_worker)
                window.sn_edit.setText("MAQHOK021-EXAMPLE")
                window.sn_edit.returnPressed.emit()
                self.assertEqual(window.capture.serial_number, "MAQHOK021-EXAMPLE")
                self.assertEqual(window.active_recipe.model_code, "10MP2-24VHA")
                self.assertEqual(window.rd_view.tabs.count(), 5)
            finally:
                window.close()

    def test_research_unlock_is_reused_after_returning_to_production(self):
        app = QApplication.instance() or QApplication([])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            shutil.copytree(PROJECT_ROOT / "config", path / "config")
            window = MainCalibratorWindow(path)
            password = os.urandom(16).hex()
            responses = [("", False), ("", True), (password, True)]
            try:
                passwords = ["", password, password, password]
                with patch.object(window.cfg_mgr, "engineer_password", side_effect=passwords), \
                        patch("ui.main_window.QInputDialog.getText", side_effect=responses) as prompt, \
                        patch("ui.main_window.QMessageBox.warning") as warning:
                    window.btn_mode_switch.click()
                    self.assertIs(window.stack.currentWidget(), window.operator_tabs)
                    self.assertIn("配置研发密码.bat", warning.call_args.args[2])
                    prompt.assert_not_called()
                    warning.reset_mock()

                    window.btn_mode_switch.click()
                    self.assertIs(window.stack.currentWidget(), window.operator_tabs)
                    warning.assert_not_called()

                    window.btn_mode_switch.click()
                    self.assertIs(window.stack.currentWidget(), window.operator_tabs)
                    warning.assert_called_once()

                    window.btn_mode_switch.click()
                    self.assertIs(window.stack.currentWidget(), window.rd_view)
                    window.btn_mode_switch.click()
                    self.assertIs(window.stack.currentWidget(), window.operator_tabs)
                    window.btn_mode_switch.click()
                    self.assertIs(window.stack.currentWidget(), window.rd_view)
                    self.assertEqual(prompt.call_count, 3)
            finally:
                window.close()


class CurrentDataTests(unittest.TestCase):
    def test_real_16mp2_cw_ccw_pairs_match_handoff_measurements(self):
        with (PROJECT_ROOT / "config" / "devices.json").open(encoding="utf-8") as file:
            settings = json.load(file)["labjack"]
        with (PROJECT_ROOT / "config" / "recipes" / "16MP2-24V.json").open(encoding="utf-8") as file:
            recipe = MotorRecipe.from_dict(json.load(file))
        fixtures = PROJECT_ROOT / "tests" / "fixtures" / recipe.model_code
        if not fixtures.is_dir():
            self.skipTest("缺少本地 16MP2-24V 正反拖实测波形")
        golden = {
            "025": (1.491, 1.318),
            "032": (-2.588, 0.988),
            "033": (-2.016, 1.118),
            "036": (1.312, 1.459),
        }
        imbalances = {}
        for serial, (geometry, hysteresis) in golden.items():
            with self.subTest(serial=serial):
                measurement = analyze_bidirectional_files(
                    fixtures / f"{serial}.npz", fixtures / f"{serial}R.npz", recipe, settings,
                )
                self.assertEqual((measurement.cw.direction, measurement.ccw.direction), (1, -1))
                self.assertTrue(measurement.cw.seq_ok and measurement.ccw.seq_ok)
                self.assertLess(abs(measurement.geometry_deg - geometry), 0.02)
                self.assertLess(abs(measurement.hysteresis_half_deg - hysteresis), 0.02)
                imbalances[serial] = measurement.cw.bemf_imbalance_pct
        self.assertLess(imbalances["032"], 1.0)
        self.assertGreater(imbalances["033"], 4.5)

        pair = analyze_bidirectional_files(fixtures / "036.npz", fixtures / "036R.npz", recipe, settings)
        aligned_recipe = replace(recipe, target_angle_deg=pair.cw.park_angle_deg)
        aligned = analyze_bidirectional_files(
            fixtures / "036.npz", fixtures / "036R.npz", aligned_recipe, settings,
        ).cw
        self.assertFalse(aligned.bemf_bal_ok)
        self.assertTrue(aligned.is_pass)
        self.assertIn("提示", aligned.root_cause_hints[0])

    def test_original_workbook_fit(self):
        xls_10 = PROJECT_ROOT.parent / "10MP2-24V.xls"
        xls_16 = PROJECT_ROOT.parent / "16MP2-24V.xls"
        if not xls_10.is_file() or not xls_16.is_file():
            self.skipTest("缺少原工位的两份实测 XLS")
        rows_10 = load_current_test_file(xls_10)
        fit_10 = fit_optimal_target_angle(rows_10)
        self.assertEqual(len(rows_10), 17)
        self.assertAlmostEqual(fit_10.corr_r, 0.7761, places=3)
        self.assertAlmostEqual(fit_10.optimal_target_deg, 0.6263, places=3)
        self.assertEqual(len(load_current_test_file(xls_16)), 28)


if __name__ == "__main__":
    unittest.main(verbosity=2)
