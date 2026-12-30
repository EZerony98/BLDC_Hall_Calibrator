# -*- coding: utf-8 -*-
"""
生产端操作界面 (Operator Mode)
遵循极简、高效、防错原则:
  - 左侧 52% 超大 Clarke-Park 同步相量收敛雷达盘
  - 右侧仅展示【残余电角度 Δθ】与【Clarke-Park 同步相量角】两个超大读数 + 闭环收敛轨迹
  - 强制扫码解锁联锁 (支持条码前缀自动匹配机型配方 + 防重码)
  - 4 颗来料质量红绿灯 + 当班良率统计 + 最近过站记录表
"""

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLayout,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from models.calibration import DspResult, IterationStep, MotorRecipe, PlcMode, PlcSnapshot
from services.database import CalibrationDatabase
from ui.radar_widget import ClarkeParkRadarWidget


class ProductionOperatorView(QWidget):
    def __init__(
        self,
        db: CalibrationDatabase,
        recipe: MotorRecipe,
        parent=None,
    ):
        super().__init__(parent)
        self.db = db
        self.recipe = recipe
        self.automatic = False

        self._build_ui()
        self.refresh_records_and_kpi()

    def _build_ui(self) -> None:
        root_lay = QHBoxLayout(self)
        root_lay.setContentsMargins(10, 8, 10, 10)
        root_lay.setSpacing(12)

        # ── 左栏 (占 54%): 超大 Clarke-Park 同步相量雷达盘 ──
        left_card = QFrame()
        left_card.setObjectName("Card")
        left_lay = QVBoxLayout(left_card)
        left_lay.setContentsMargins(12, 10, 12, 10)

        hdr_lay = QHBoxLayout()
        lbl_title = self._wrapped_label("Clarke-Park 同步相量雷达盘")
        lbl_title.setStyleSheet("font-size: 15px; font-weight: bold; color: #38bdf8;")
        self.lbl_plc_step = self._wrapped_label("手动反拖 · T7 实测")
        self.lbl_plc_step.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.lbl_plc_step.setStyleSheet("font-size: 13px; font-weight: bold; color: #94a3b8;")
        hdr_lay.addWidget(lbl_title, stretch=1)
        hdr_lay.addWidget(self.lbl_plc_step)
        left_lay.addLayout(hdr_lay)

        self.radar = ClarkeParkRadarWidget()
        self.radar.setMinimumSize(300, 260)
        left_lay.addWidget(self.radar, stretch=1)

        root_lay.addWidget(left_card, stretch=54)

        # ── 右栏 (占 46%): 巨型 PASS/NG 横幅 + 双核心读数 + 扫码联锁 + 过站记录 ──
        results_scroll = QScrollArea()
        results_scroll.setFrameShape(QFrame.Shape.NoFrame)
        results_scroll.setWidgetResizable(True)
        results_scroll.verticalScrollBar().setStyleSheet("""
            QScrollBar:vertical { width: 10px; background: #0b1018; margin-left: 2px; }
            QScrollBar::handle:vertical { background: #475569; border-radius: 4px; min-height: 24px; }
            QScrollBar::handle:vertical:hover { background: #64748b; }
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
            QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: none; }
        """)
        right_panel = QWidget()
        right_lay = QVBoxLayout(right_panel)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.setSpacing(10)
        right_lay.setSizeConstraint(QLayout.SizeConstraint.SetMinimumSize)
        results_scroll.setWidget(right_panel)
        root_lay.addWidget(results_scroll, stretch=46)

        # 1. 判定横幅与双核心大字卡
        judge_card = QFrame()
        judge_card.setObjectName("Card")
        j_lay = QVBoxLayout(judge_card)
        j_lay.setContentsMargins(14, 12, 14, 12)
        j_lay.setSpacing(10)

        self.lbl_banner = self._wrapped_label("请输入或扫描电机 SN")
        self.lbl_banner.setAlignment(Qt.AlignCenter)
        self.lbl_banner.setTextFormat(Qt.TextFormat.PlainText)
        self.lbl_banner.setMinimumHeight(52)
        self.lbl_banner.setStyleSheet(
            "background-color: #1e293b; color: #f8fafc; font-size: 20px; font-weight: 900; border-radius: 8px;"
        )
        j_lay.addWidget(self.lbl_banner)

        num_grid = QGridLayout()
        num_grid.setSpacing(10)
        num_grid.setColumnStretch(0, 1)
        num_grid.setColumnStretch(1, 1)

        box_d = QFrame()
        box_d.setObjectName("SubBox")
        bd_lay = QVBoxLayout(box_d)
        bd_lay.setContentsMargins(8, 8, 8, 8)
        lbl_dk = self._wrapped_label("残余电角度偏差 Δθ")
        lbl_dk.setAlignment(Qt.AlignCenter)
        lbl_dk.setStyleSheet("color: #94a3b8; font-size: 12px;")
        self.lbl_val_delta = QLabel("--.--°")
        self.lbl_val_delta.setAlignment(Qt.AlignCenter)
        self._set_angle_color(self.lbl_val_delta, "#f59e0b")
        bd_lay.addWidget(lbl_dk)
        bd_lay.addWidget(self.lbl_val_delta)

        box_p = QFrame()
        box_p.setObjectName("SubBox")
        bp_lay = QVBoxLayout(box_p)
        bp_lay.setContentsMargins(8, 8, 8, 8)
        lbl_pk = self._wrapped_label("Clarke-Park 同步相量角")
        lbl_pk.setAlignment(Qt.AlignCenter)
        lbl_pk.setStyleSheet("color: #94a3b8; font-size: 12px;")
        self.lbl_val_park = QLabel("--.--°")
        self.lbl_val_park.setAlignment(Qt.AlignCenter)
        self._set_angle_color(self.lbl_val_park, "#38bdf8")
        bp_lay.addWidget(lbl_pk)
        bp_lay.addWidget(self.lbl_val_park)

        num_grid.addWidget(box_d, 0, 0)
        num_grid.addWidget(box_p, 0, 1)
        j_lay.addLayout(num_grid)

        self.lbl_iter_trail = self._wrapped_label("闭环分度轨迹: 尚未开始")
        self.lbl_iter_trail.setStyleSheet(
            "background-color: #0d1420; color: #cbd5e1; padding: 8px 10px; border-radius: 6px; font-weight: bold;"
        )
        j_lay.addWidget(self.lbl_iter_trail)
        right_lay.addWidget(judge_card)

        # 2. 扫码强制联锁与 4 颗来料质量红绿灯
        scan_card = QFrame()
        scan_card.setObjectName("Card")
        s_lay = QVBoxLayout(scan_card)
        s_lay.setContentsMargins(14, 10, 14, 10)
        s_lay.setSpacing(8)

        bc_row = QHBoxLayout()
        self.btn_record = QPushButton("记录本次测量")
        self.btn_record.setEnabled(False)
        bc_row.addWidget(self.btn_record)
        bc_row.addStretch()
        s_lay.addLayout(bc_row)

        led_row = QHBoxLayout()
        self.led_bemf = self._make_led("三相反电势: 待检")
        self.led_seq = self._make_led("霍尔相序: 待检")
        self.led_duty = self._make_led("磁钢占空比: 待检")
        self.led_sym = self._make_led("120°对称度: 待检")
        for w_led in (self.led_bemf, self.led_seq, self.led_duty, self.led_sym):
            led_row.addWidget(w_led, stretch=1)
        s_lay.addLayout(led_row)
        right_lay.addWidget(scan_card)

        # 3. 当班统计与最近过站记录表
        rec_card = QFrame()
        rec_card.setObjectName("Card")
        r_lay = QVBoxLayout(rec_card)
        r_lay.setContentsMargins(14, 10, 14, 10)

        kpi_row = QHBoxLayout()
        self.lbl_kpi = self._wrapped_label("当班统计: 总计 0 台  |  合格 0 台  |  直通率 --%  |  平均调角 -- 次")
        self.lbl_kpi.setStyleSheet("font-weight: bold; color: #10b981;")
        btn_csv = QPushButton("📥 导出当班 CSV")
        btn_csv.setObjectName("BtnSecondary")
        btn_csv.clicked.connect(self._export_csv)
        kpi_row.addWidget(self.lbl_kpi, stretch=1)
        kpi_row.addWidget(btn_csv)
        r_lay.addLayout(kpi_row)

        self.tbl_records = QTableWidget(0, 7)
        self.tbl_records.setAlternatingRowColors(True)
        self.tbl_records.setHorizontalHeaderLabels(
            ["电机 SN", "机型", "初测角", "终测相量角", "调角次数", "结果", "来源"]
        )
        header = self.tbl_records.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeToContents)
        header.setStretchLastSection(True)
        self.tbl_records.setEditTriggers(QTableWidget.NoEditTriggers)
        r_lay.addWidget(self.tbl_records, stretch=1)

        right_lay.addWidget(rec_card, stretch=1)

        self.radar.update_state(self.recipe, None, [])

    @staticmethod
    def _wrapped_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        return label

    @staticmethod
    def _set_angle_color(label: QLabel, color: str) -> None:
        label.setStyleSheet(f"font-family: Consolas; font-size: 34px; font-weight: 900; color: {color};")

    def _make_led(self, text: str) -> QLabel:
        lbl = self._wrapped_label(text)
        lbl.setAlignment(Qt.AlignCenter)
        lbl.setStyleSheet(
            "background-color: #1c2738; color: #94a3b8; border-radius: 5px; padding: 5px 6px; font-size: 12px; font-weight: bold;"
        )
        return lbl

    def _set_led_state(self, lbl: QLabel, title: str, state: Optional[bool], *, warning: bool = False) -> None:
        if state is None:
            lbl.setText(f"{title}: 待检")
            lbl.setStyleSheet(
                "background-color: #1c2738; color: #94a3b8; border-radius: 5px; padding: 5px 6px; font-size: 12px; font-weight: bold;"
            )
        elif state and warning:
            lbl.setText(f"● {title} 偏高")
            lbl.setStyleSheet(
                "background-color: #392c19; color: #fbbf24; border: 1px solid #a16207;"
                "border-radius: 5px; padding: 5px 6px; font-size: 12px; font-weight: bold;"
            )
        elif state:
            lbl.setText(f"● {title}: 正常")
            lbl.setStyleSheet(
                "background-color: rgba(16,185,129,0.18); color: #10b981; border: 1px solid #10b981; border-radius: 5px; padding: 5px 6px; font-size: 12px; font-weight: bold;"
            )
        else:
            lbl.setText(f"✘ {title}: 异常")
            lbl.setStyleSheet(
                "background-color: rgba(239,68,68,0.22); color: #f87171; border: 1px solid #ef4444; border-radius: 5px; padding: 5px 6px; font-size: 12px; font-weight: bold;"
            )

    def set_recipe(self, recipe: MotorRecipe) -> None:
        self.recipe = recipe
        self.clear_measurement()

    def clear_measurement(self, message: str = "等待当前 SN 的测量") -> None:
        self.radar.update_state(self.recipe, None, [])
        self.lbl_val_delta.setText("—")
        self.lbl_val_park.setText("—")
        self._set_angle_color(self.lbl_val_delta, "#f59e0b")
        self._set_angle_color(self.lbl_val_park, "#38bdf8")
        self._set_led_state(self.led_bemf, "三相反电势", None)
        self.led_bemf.setToolTip("")
        self._set_led_state(self.led_seq, "霍尔相序", None)
        self._set_led_state(self.led_duty, "磁钢占空比", None)
        self._set_led_state(self.led_sym, "120°对称度", None)
        self.lbl_iter_trail.setText("闭环分度轨迹：尚未开始" if self.automatic else "等待有效实测帧")
        self.lbl_banner.setText(message)
        self.lbl_banner.setStyleSheet(
            "background-color: #1e3a5b; color: #e6eef8; font-size: 17px; padding: 8px; border-radius: 8px;"
        )

    def set_automatic(self, automatic: bool) -> None:
        self.automatic = automatic
        self.radar.automatic = automatic
        self.btn_record.setVisible(not automatic)
        if not automatic:
            self.lbl_plc_step.setText("手动反拖 · T7 实测")
            self.lbl_plc_step.setToolTip("")
        self.clear_measurement()

    def on_plc_snapshot(self, snap: PlcSnapshot) -> None:
        if not snap.connected:
            self.lbl_plc_step.setText("PLC 未连接")
            self.lbl_plc_step.setToolTip("")
            return
        state_names = {
            0: "0-待机空位",
            10: "10-准备装夹",
            20: "20-伺服反拖加速中",
            30: "30-伺服稳速采集中",
            40: "40-夹爪锁磁钢分度中",
            50: "50-分度完成",
            90: "90-本台标定完成待下料",
            99: "99-工装急停/伺服报警",
        }
        step = state_names.get(snap.step_state, f"步序 {snap.step_state}")
        self.lbl_plc_step.setText(step if snap.mode == PlcMode.AUTO else "PLC · T7 实测")
        self.lbl_plc_step.setToolTip(snap.mode_label)

    def on_measurement(self, frame, res: DspResult, iterations: List[IterationStep]) -> None:
        self.radar.update_state(self.recipe, res, iterations)
        self.lbl_val_delta.setText(f"{res.delta_elec_deg:+.2f}°" if res.angle_valid else "—")
        self.lbl_val_park.setText(f"{res.park_angle_deg:+.2f}°" if res.angle_valid else "—")

        self._set_led_state(
            self.led_bemf, f"反电势 {res.bemf_imbalance_pct:.2f}%", res.bemf_ok,
            warning=not res.bemf_bal_ok,
        )
        peaks = " / ".join(f"{peak:.4f}" for peak in res.bemf_peak_v)
        self.led_bemf.setToolTip(
            f"U / V / W 峰值 {peaks} V\n"
            f"幅值不平衡 {res.bemf_imbalance_pct:.2f}% · 提示上限 {self.recipe.bemf_imbalance_limit_pct:.2f}%"
        )
        self._set_led_state(self.led_seq, "霍尔相序", res.seq_ok)
        self._set_led_state(self.led_duty, f"占空比({res.duty_cycles_pct[0]:.0f}%)", res.duty_ok)
        self._set_led_state(self.led_sym, "120°对称", res.sym_ok)

        if not self.automatic:
            self.lbl_iter_trail.setText(f"实测转速 {res.rpm_mech:.0f} RPM · 电频率 {res.elec_freq_hz:.1f} Hz")
            if res.is_pass:
                self.lbl_banner.setText("本帧检测合格")
                self.lbl_banner.setStyleSheet(
                    "background-color: #065f46; color: #ecfdf5; font-size: 18px; font-weight: bold; border-radius: 8px;"
                )
            else:
                note = res.ng_reasons[0] if not res.incoming_ok and res.ng_reasons else "本帧角度超出公差"
                self.lbl_banner.setText(note)
                self.lbl_banner.setStyleSheet(
                    "background-color: #78350f; color: #fff7ed; font-size: 17px; padding: 6px; border-radius: 8px;"
                )
            return

        trail_parts = [f"#{s.iter_no}:{s.measured_park_deg:+.2f}°" for s in iterations]
        last_cmd = iterations[-1].cmd_mech_deg if iterations else 0.0
        self.lbl_iter_trail.setText(
            f"收敛轨迹: {' → '.join(trail_parts)}   |   下发轴机械角: {last_cmd:+.2f}° (P={self.recipe.pole_pairs})"
        )

        if not res.is_pass and res.incoming_ok:
            self.lbl_banner.setText(
                f"⚡ 第 {len(iterations)}/{self.recipe.max_adjust_iterations} 次自动分度修调中 (下发机械角 {last_cmd:+.2f}°)"
            )
            self.lbl_banner.setStyleSheet(
                "background-color: #d97706; color: #0f172a; font-size: 19px; font-weight: 900; border-radius: 8px;"
            )

    def on_cycle_finished(self, status: str, msg: str, res: DspResult, iterations: List[IterationStep]) -> None:
        if status == "PASS":
            QApplication.beep()
            self.lbl_banner.setText(f"✔ PASS 合格 · {msg}")
            self.lbl_banner.setStyleSheet(
                "background-color: #10b981; color: #022c22; font-size: 20px; font-weight: 900; border-radius: 8px;"
            )
            self._set_angle_color(self.lbl_val_delta, "#10b981")
            self._set_angle_color(self.lbl_val_park, "#10b981")
        else:
            self.lbl_banner.setText(f"✘ NG 拦截 — {msg}")
            self.lbl_banner.setStyleSheet(
                "background-color: #ef4444; color: #ffffff; font-size: 18px; font-weight: 900; border-radius: 8px;"
            )
            self._set_angle_color(self.lbl_val_delta, "#ef4444")

        self.refresh_records_and_kpi()

    def refresh_records_and_kpi(self) -> None:
        total, passed, avg_iter = self.db.fetch_shift_summary()
        rate = f"{passed / total * 100.0:.1f}%" if total else "—"
        self.lbl_kpi.setText(
            f"当班统计: 总计 {total} 台  |  合格 {passed} 台  |  直通率 {rate}  |  平均调角 {avg_iter:.1f} 次"
        )

        rows = self.db.fetch_recent_records(limit=25)
        self.tbl_records.setRowCount(len(rows))
        for r_i, r in enumerate(rows):
            vals = [
                str(r["motor_barcode"]),
                str(r["model_code"]),
                "—" if r["init_park_deg"] is None else f"{r['init_park_deg']:+.2f}°",
                "—" if r["final_park_deg"] is None else f"{r['final_park_deg']:+.2f}°",
                str(r["iter_count"]),
                str(r["result_status"]),
                {"T7": "手动实测", "PLC": "PLC 闭环"}.get(r["source_kind"], "历史"),
            ]
            for c_i, val in enumerate(vals):
                item = QTableWidgetItem(val)
                item.setTextAlignment(Qt.AlignCenter)
                if c_i in (0, 1):
                    item.setToolTip(val)
                if c_i == 5 and r["source_kind"] != "legacy":
                    item.setForeground(
                        Qt.green if val == "PASS" else Qt.red
                    )
                self.tbl_records.setItem(r_i, c_i, item)

    def _export_csv(self) -> None:
        path_str, _ = QFileDialog.getSaveFileName(
            self, "导出当班生产标定报表", "BLDC霍尔生产标定报表.csv", "CSV Files (*.csv)"
        )
        if not path_str:
            return
        cnt = self.db.export_records_csv(Path(path_str), shift_only=True)
        QMessageBox.information(self, "导出完成", f"已成功导出 {cnt} 条生产标定记录至:\n{path_str}")
