# -*- coding: utf-8 -*-
"""
研发工程师深度分析工作台 (R&D Engineer Mode)
包含 5 大专业分析视图:
  Tab 1: 6通道同步示波器 (缩放/游标) + Clarke 空间矢量圆度 + 同步系展开轨迹
  Tab 2: 霍尔占空比 (0.01%) + 6换相扇区宽度柱状图 + 多极逐极一致性 + 根因诊断
  Tab 3: 反电势/霍尔 FFT 频谱与 THD + 夹爪过盈配合回弹散点拟合分析
  Tab 4: 后道 CW/CCW 电流表 (.xls/.xlsx/.csv) 导入线性回归定标向导 + 多机型配方编辑器
  Tab 5: 批次 SPC 直方图与 CP / CPK 过程能力统计看板
"""

from dataclasses import replace
from pathlib import Path
from typing import Callable, List, Optional
import numpy as np
import pyqtgraph as pg

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from models.acquisition import BidirectionalMeasurement
from models.calibration import DspResult, IterationStep, MotorRecipe, WaveformFrame
from services.acquisition_service import analyze_reading
from services.clarke_park import wrap_deg
from services.config_service import ConfigAndRecipeManager
from services.database import CalibrationDatabase
from services.recipe_fitter import fit_optimal_target_angle, load_current_test_file
from services.waveform_io import load_waveform_file, save_waveform_npz
from workers.acquisition_worker import BidirectionalAnalysisWorker


pg.setConfigOptions(antialias=True, background="#0b1018", foreground="#94a3b8")


class RdEngineerWorkspace(QWidget):
    activity_changed = Signal()

    def __init__(
        self,
        base_dir: Path,
        cfg_mgr: ConfigAndRecipeManager,
        db: CalibrationDatabase,
        recipe: MotorRecipe,
        on_single_capture: Callable[[], None],
        on_bidirectional_capture: Callable[[], None],
        on_recipe_saved: Callable[[MotorRecipe], None],
        parent=None,
    ):
        super().__init__(parent)
        self.base_dir = base_dir
        self.cfg_mgr = cfg_mgr
        self.db = db
        self.on_single_capture = on_single_capture
        self.on_bidirectional_capture = on_bidirectional_capture
        self.on_recipe_saved = on_recipe_saved

        self.recipe = recipe
        self.last_frame: Optional[WaveformFrame] = None
        self.last_res: Optional[DspResult] = None
        self.displaying_file = False
        self._last_fit_opt_deg: Optional[float] = None
        self._offline_worker: Optional[BidirectionalAnalysisWorker] = None
        self._closing = False

        self._build_ui()
        self.load_recipe_into_form(self.recipe)

    def _build_ui(self) -> None:
        root_lay = QVBoxLayout(self)
        root_lay.setContentsMargins(10, 6, 10, 10)
        root_lay.setSpacing(8)

        # 顶部研发工具条
        bar = QFrame()
        bar.setObjectName("Card")
        b_lay = QVBoxLayout(bar)
        b_lay.setContentsMargins(12, 8, 12, 8)

        self.btn_single = QPushButton("▶ 单次采集并全维解算")
        self.btn_single.clicked.connect(self.on_single_capture)

        self.btn_bidir = QPushButton("⇄ CW+CCW 双向测霍尔磁滞")
        self.btn_bidir.setObjectName("BtnSecondary")
        self.btn_bidir.clicked.connect(self.on_bidirectional_capture)

        btn_save_wf = QPushButton("💾 保存当前六路波形 (.npz)")
        btn_save_wf.setObjectName("BtnSecondary")
        btn_save_wf.clicked.connect(self._save_current_waveform)

        btn_load_wf = QPushButton("📂 加载离线波形复盘 (.npz/.csv)")
        btn_load_wf.setObjectName("BtnSecondary")
        btn_load_wf.clicked.connect(self._load_offline_waveform)

        self.btn_offline_bidir = QPushButton("⇄ 加载 CW+CCW 双波形算磁滞")
        self.btn_offline_bidir.setObjectName("BtnSecondary")
        self.btn_offline_bidir.clicked.connect(self._load_offline_bidirectional)

        self.lbl_rd_summary = QLabel("就绪 — 点击【单次采集】或【加载离线波形】查看全维分析数据")
        self.lbl_rd_summary.setStyleSheet("color: #38bdf8; font-weight: bold;")
        self.lbl_rd_summary.setWordWrap(True)

        live_actions = QHBoxLayout()
        live_actions.addWidget(self.btn_single)
        live_actions.addWidget(self.btn_bidir)
        live_actions.addWidget(btn_save_wf)
        live_actions.addStretch()
        file_actions = QHBoxLayout()
        file_actions.addWidget(btn_load_wf)
        file_actions.addWidget(self.btn_offline_bidir)
        file_actions.addStretch()
        b_lay.addLayout(live_actions)
        b_lay.addLayout(file_actions)
        b_lay.addWidget(self.lbl_rd_summary)
        root_lay.addWidget(bar)

        # 5 大专业分析 Tab
        self.tabs = QTabWidget()
        self.tabs.addTab(self._build_tab1_scope(), "Tab 1 · 同步示波器与Clarke轨迹")
        self.tabs.addTab(self._build_tab2_diag(), "Tab 2 · 充磁占空比与6扇区诊断")
        self.tabs.addTab(self._build_tab3_fft_spring(), "Tab 3 · FFT频谱与过盈回弹分析")
        self.tabs.addTab(self._build_tab4_fitter_recipe(), "Tab 4 · 后道电流回归定标与配方库")
        self.tabs.addTab(self._build_tab5_spc(), "Tab 5 · 批次SPC与CPK统计")
        self.tabs.currentChanged.connect(self._on_tab_changed)
        root_lay.addWidget(self.tabs, stretch=1)

    # ── Tab 1: 6通道示波器 + Clarke 轨迹圆 + 同步系展开 ──
    def _build_tab1_scope(self) -> QWidget:
        w = QWidget()
        grid = QGridLayout(w)
        grid.setSpacing(10)

        self.plt_bemf = pg.PlotWidget(title="三相反电势原始波形 Ua / Ub / Uc (V) — 支持滚轮缩放")
        self.plt_bemf.addLegend(offset=(10, 10))
        self.plt_bemf.showGrid(x=True, y=True, alpha=0.25)

        self.plt_hall = pg.PlotWidget(title="三路霍尔数字方波 H_A / H_B / H_C (分层显示)")
        self.plt_hall.showGrid(x=True, y=True, alpha=0.25)
        self.plt_hall.setXLink(self.plt_bemf)

        self.lbl_cursor = QLabel("双游标 Δt — · Δθe —")
        self.lbl_cursor.setStyleSheet("color: #a2b4c9;")
        self._scope_cursors = (
            pg.InfiniteLine(pos=5, angle=90, movable=True, pen=pg.mkPen("#fbbf24", width=1.5)),
            pg.InfiniteLine(pos=15, angle=90, movable=True, pen=pg.mkPen("#38bdf8", width=1.5)),
        )
        self._hall_cursors = (
            pg.InfiniteLine(pos=5, angle=90, pen=pg.mkPen("#fbbf24", width=1.0)),
            pg.InfiniteLine(pos=15, angle=90, pen=pg.mkPen("#38bdf8", width=1.0)),
        )
        for cursor in self._scope_cursors:
            cursor.sigPositionChanged.connect(self._update_cursors)

        self.plt_clarke = pg.PlotWidget(title="反电势 Clarke 空间矢量圆 (Uα vs Uβ)")
        self.plt_clarke.setAspectLocked(True)
        self.plt_clarke.showGrid(x=True, y=True, alpha=0.25)

        self.plt_dq = pg.PlotWidget(title="同步旋转系霍尔分量展开轨迹 Hd(θ) / Hq(θ) vs 机械角(°)")
        self.plt_dq.showGrid(x=True, y=True, alpha=0.25)

        grid.addWidget(self.plt_bemf, 0, 0)
        grid.addWidget(self.plt_clarke, 0, 1)
        grid.addWidget(self.plt_hall, 1, 0)
        grid.addWidget(self.plt_dq, 1, 1)
        grid.addWidget(self.lbl_cursor, 2, 0, 1, 2)
        grid.setColumnStretch(0, 62)
        grid.setColumnStretch(1, 38)
        return w

    # ── Tab 2: 占空比 + 6扇区宽度 + 逐极对比 + 根因报告 ──
    def _build_tab2_diag(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(10)

        self.lbl_diag_metrics = QLabel("等待数据...")
        self.lbl_diag_metrics.setStyleSheet(
            "background-color: #0d1420; padding: 10px; border-radius: 6px; font-family: Consolas; font-size: 13px; color: #e2e8f0;"
        )
        lay.addWidget(self.lbl_diag_metrics)

        mid = QHBoxLayout()
        self.plt_sectors = pg.PlotWidget(title="6 个霍尔换相扇区电角度宽度 (°) — 绿虚线为理想 60.0°")
        self.plt_sectors.showGrid(x=False, y=True, alpha=0.25)

        self.plt_poles = pg.PlotWidget(title="逐极对独立 Clarke-Park 相量角 (°) — 多极充磁均匀度检查")
        self.plt_poles.showGrid(x=False, y=True, alpha=0.25)

        mid.addWidget(self.plt_sectors, stretch=55)
        mid.addWidget(self.plt_poles, stretch=45)
        lay.addLayout(mid, stretch=1)

        self.txt_root_cause = QTextEdit()
        self.txt_root_cause.setReadOnly(True)
        self.txt_root_cause.setMaximumHeight(110)
        self.txt_root_cause.setStyleSheet(
            "background-color: #0d1420; border: 1px solid #26354a; border-radius: 6px; padding: 6px; color: #38bdf8;"
        )
        lay.addWidget(self.txt_root_cause)
        return w

    # ── Tab 3: FFT 谐波频谱 + 过盈配合回弹散点拟合 ──
    def _build_tab3_fft_spring(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setSpacing(10)

        self.plt_fft = pg.PlotWidget(title="反电势与霍尔方波 FFT 频谱分析")
        self.plt_fft.addLegend(offset=(10, 10))
        self.plt_fft.showGrid(x=True, y=True, alpha=0.25)

        right_box = QVBoxLayout()
        self.plt_spring = pg.PlotWidget(title="工装夹爪过盈配合回弹特性 (指令机械角 Δθ_cmd vs 实际滑移角 Δθ_moved)")
        self.plt_spring.showGrid(x=True, y=True, alpha=0.25)
        self.lbl_spring_fit = QLabel("提示: 在生产模式跑过几台自动分度闭环后，此处将自动拟合实测回弹倍率。")
        self.lbl_spring_fit.setStyleSheet("color: #10b981; font-weight: bold; padding: 4px;")
        btn_refresh_sp = QPushButton("🔄 刷新历史回弹拟合数据")
        btn_refresh_sp.setObjectName("BtnSecondary")
        btn_refresh_sp.clicked.connect(self.refresh_springback_plot)

        right_box.addWidget(self.plt_spring, stretch=1)
        right_box.addWidget(self.lbl_spring_fit)
        right_box.addWidget(btn_refresh_sp)

        lay.addWidget(self.plt_fft, stretch=50)
        lay.addLayout(right_box, stretch=50)
        return w

    # ── Tab 4: 后道电流导入线性回归定标 + 多机型配方编辑 ──
    def _build_tab4_fitter_recipe(self) -> QWidget:
        w = QWidget()
        lay = QHBoxLayout(w)
        lay.setSpacing(14)

        # 左半边: 后道 Excel/CSV 电流回归向导
        fit_card = QFrame()
        fit_card.setObjectName("SubBox")
        f_lay = QVBoxLayout(fit_card)
        f_lay.setContentsMargins(12, 10, 12, 10)

        lbl_ft = QLabel("▎跨工位后道 CW/CCW 电流表导入线性回归定标器")
        lbl_ft.setStyleSheet("font-size: 14px; font-weight: bold; color: #38bdf8;")
        f_lay.addWidget(lbl_ft)

        btn_row = QHBoxLayout()
        btn_import_xls = QPushButton("📂 导入后道电流测试表 (.xls / .xlsx / .csv)")
        btn_import_xls.clicked.connect(self._on_import_current_sheet)
        self.btn_apply_opt = QPushButton("⚡ 将最优目标角填入右侧配方")
        self.btn_apply_opt.setObjectName("BtnSuccess")
        self.btn_apply_opt.setEnabled(False)
        self.btn_apply_opt.clicked.connect(self._apply_fitted_angle_to_form)
        btn_row.addWidget(btn_import_xls)
        btn_row.addWidget(self.btn_apply_opt)
        f_lay.addLayout(btn_row)

        self.plt_reg = pg.PlotWidget(title="正反转电流差 ΔI = I_CW - I_CCW (mA) vs 霍尔角度 (°)")
        self.plt_reg.showGrid(x=True, y=True, alpha=0.25)
        f_lay.addWidget(self.plt_reg, stretch=1)

        self.lbl_reg_info = QLabel(
            "可直接导入上级目录的 10MP2-24V.xls 或 16MP2-24V.xls 验证自动线性回归定标！"
        )
        self.lbl_reg_info.setWordWrap(True)
        self.lbl_reg_info.setStyleSheet(
            "background-color: #141c28; padding: 8px; border-radius: 6px; color: #e2e8f0; font-weight: bold;"
        )
        f_lay.addWidget(self.lbl_reg_info)

        # 右半边: 多机型 JSON 配方参数编辑器
        rec_card = QFrame()
        rec_card.setObjectName("SubBox")
        r_lay = QVBoxLayout(rec_card)
        r_lay.setContentsMargins(14, 10, 14, 10)

        lbl_rt = QLabel("▎多机型工艺配方编辑器 (保存后即刻同步生产模式)")
        lbl_rt.setStyleSheet("font-size: 14px; font-weight: bold; color: #10b981;")
        r_lay.addWidget(lbl_rt)

        form = QFormLayout()
        form.setSpacing(6)
        form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)

        self.edt_model_code = QLineEdit()
        self.edt_bc_prefix = QLineEdit()
        self.edt_desc = QLineEdit()

        self.spn_poles = QSpinBox()
        self.spn_poles.setRange(1, 24)

        self.spn_nominal_hall_shift = QDoubleSpinBox()
        self.spn_nominal_hall_shift.setRange(-180.0, 180.0)
        self.spn_nominal_hall_shift.setDecimals(3)
        self.spn_nominal_hall_shift.setSingleStep(0.05)

        self.spn_target_deg = QDoubleSpinBox()
        self.spn_target_deg.setRange(-60.0, 60.0)
        self.spn_target_deg.setDecimals(3)
        self.spn_target_deg.setSingleStep(0.05)

        self.spn_tol_deg = QDoubleSpinBox()
        self.spn_tol_deg.setRange(0.05, 5.0)
        self.spn_tol_deg.setDecimals(2)
        self.spn_tol_deg.setSingleStep(0.05)

        self.spn_servo_rpm = QDoubleSpinBox()
        self.spn_servo_rpm.setRange(100.0, 10000.0)
        self.spn_servo_rpm.setDecimals(0)
        self.spn_servo_rpm.setSingleStep(100.0)

        self.cmb_ain_range = QComboBox()
        self.cmb_ain_range.addItems(["10.0", "1.0"])

        self.spn_spring = QDoubleSpinBox()
        self.spn_spring.setRange(0.80, 3.00)
        self.spn_spring.setDecimals(2)
        self.spn_spring.setSingleStep(0.02)

        self.spn_deadband = QDoubleSpinBox()
        self.spn_deadband.setRange(0.0, 2.0)
        self.spn_deadband.setDecimals(2)
        self.spn_deadband.setSingleStep(0.01)

        self.spn_max_iter = QSpinBox()
        self.spn_max_iter.setRange(1, 10)

        self.spn_duty_min = QDoubleSpinBox()
        self.spn_duty_max = QDoubleSpinBox()
        duty_range = QWidget()
        duty_layout = QHBoxLayout(duty_range)
        duty_layout.setContentsMargins(0, 0, 0, 0)
        for control in (self.spn_duty_min, self.spn_duty_max):
            control.setRange(0.0, 100.0)
            control.setDecimals(2)
            control.setSuffix("%")
        duty_layout.addWidget(self.spn_duty_min)
        duty_layout.addWidget(QLabel("至"))
        duty_layout.addWidget(self.spn_duty_max)

        self.spn_inter_phase_tol = QDoubleSpinBox()
        self.spn_inter_phase_tol.setRange(0.0, 180.0)
        self.spn_inter_phase_tol.setDecimals(2)
        self.spn_bemf_imbalance_limit = QDoubleSpinBox()
        self.spn_bemf_imbalance_limit.setRange(0.0, 300.0)
        self.spn_bemf_imbalance_limit.setDecimals(2)
        self.spn_bemf_imbalance_limit.setSuffix("%")

        form.addRow("机型编码", self.edt_model_code)
        form.addRow("扫码识别前缀", self.edt_bc_prefix)
        form.addRow("机型描述", self.edt_desc)
        form.addRow("极对数 P", self.spn_poles)
        form.addRow("拓扑基准角 (°)", self.spn_nominal_hall_shift)
        form.addRow("正向目标角 (°)", self.spn_target_deg)
        form.addRow("合格公差 (±°)", self.spn_tol_deg)
        form.addRow("T7 模拟量程 (±V)", self.cmb_ain_range)
        form.addRow("霍尔占空比范围", duty_range)
        form.addRow("120° 相间角容差 (°)", self.spn_inter_phase_tol)
        form.addRow("反电势不平衡提示上限", self.spn_bemf_imbalance_limit)
        form.addRow("反拖目标转速 (RPM)", self.spn_servo_rpm)
        form.addRow("夹爪回弹增益", self.spn_spring)
        form.addRow("起滑死区角 (°)", self.spn_deadband)
        form.addRow("最大调角次数", self.spn_max_iter)
        form_widget = QWidget()
        form_widget.setLayout(form)
        scroll = QScrollArea()
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(form_widget)
        r_lay.addWidget(scroll, stretch=1)

        btn_save_rec = QPushButton("💾 保存并发布当前机型配方")
        btn_save_rec.setObjectName("BtnSuccess")
        btn_save_rec.clicked.connect(self._save_recipe_from_form)
        r_lay.addWidget(btn_save_rec)

        lay.addWidget(fit_card, stretch=56)
        lay.addWidget(rec_card, stretch=44)
        return w

    # ── Tab 5: 批次 SPC 直方图与 CPK 统计 ──
    def _build_tab5_spc(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(10)

        top = QHBoxLayout()
        self.lbl_spc_kpi = QLabel("批次过程能力统计: 暂无足够样本")
        self.lbl_spc_kpi.setStyleSheet("font-size: 14px; font-weight: bold; color: #10b981;")
        btn_ref = QPushButton("🔄 刷新当前机型 SPC / CPK 分布")
        btn_ref.clicked.connect(self.refresh_spc_plot)
        top.addWidget(self.lbl_spc_kpi, stretch=1)
        top.addWidget(btn_ref)
        lay.addLayout(top)

        self.plt_spc = pg.PlotWidget(title="当前机型终测 Clarke-Park 相量角分布直方图与规格限 (LSL / USL)")
        self.plt_spc.showGrid(x=True, y=True, alpha=0.25)
        lay.addWidget(self.plt_spc, stretch=1)
        return w

    # ══════════ 数据更新与事件响应 ══════════
    def load_recipe_into_form(self, recipe: MotorRecipe) -> None:
        self.recipe = recipe
        self.edt_model_code.setText(recipe.model_code)
        self.edt_bc_prefix.setText(recipe.barcode_prefix)
        self.edt_desc.setText(recipe.description)
        self.spn_poles.setValue(recipe.pole_pairs)
        self.spn_nominal_hall_shift.setValue(wrap_deg(recipe.nominal_hall_shift_deg))
        reference_label = recipe.bemf_angle_reference.label if recipe.bemf_angle_reference else "当前波形基准"
        self.spn_nominal_hall_shift.setToolTip(f"相对于{reference_label}的正向拓扑角，反向自动加 180°")
        self.spn_target_deg.setValue(recipe.target_angle_deg)
        self.spn_tol_deg.setValue(recipe.pass_tolerance_deg)
        self.spn_servo_rpm.setValue(recipe.servo_target_rpm)
        self.cmb_ain_range.setCurrentText("1.0" if recipe.ain_range_v <= 1.5 else "10.0")
        self.spn_spring.setValue(recipe.springback_gain)
        self.spn_deadband.setValue(recipe.deadband_mech_deg)
        self.spn_max_iter.setValue(recipe.max_adjust_iterations)
        duty_min, duty_max = recipe.duty_limit_pct
        self.spn_duty_min.setValue(duty_min)
        self.spn_duty_max.setValue(duty_max)
        self.spn_inter_phase_tol.setValue(recipe.inter_phase_tol_deg)
        self.spn_bemf_imbalance_limit.setValue(recipe.bemf_imbalance_limit_pct)

    def on_measurement(self, frame: WaveformFrame, res: DspResult, iterations: List[IterationStep]) -> None:
        self.last_frame = frame
        self.last_res = res
        self.lbl_rd_summary.setText(
            f"[{frame.source_label}]  相量角={res.park_angle_deg:+.3f}° | 残余电角Δθ={res.delta_elec_deg:+.3f}° "
            f"(折算轴机械角 {res.delta_net_mech_deg:+.3f}°) | 转速={res.rpm_mech:.1f} RPM | 圆度={res.clarke_roundness_pct:.1f}%"
        )
        self._render_tab1(frame, res)
        self._render_tab2(res)
        self._render_tab3_fft(res)

    @Slot(object)
    def on_bidir_result(self, measurement: BidirectionalMeasurement) -> None:
        if self._closing:
            return
        lines = [
            f"几何中心角 {measurement.geometry_deg:+.3f}°",
            f"霍尔磁滞半角 {measurement.hysteresis_half_deg:+.3f}°",
        ]
        for label, result in (("CW", measurement.cw), ("CCW", measurement.ccw)):
            duties = " / ".join(f"{duty:.2f}%" for duty in result.duty_cycles_pct)
            lines.extend([
                "",
                f"{label} 相量角 {result.park_angle_deg:+.3f}° · 转速 {result.rpm_mech:.0f} RPM",
                f"霍尔 A / B / C 占空比 {duties}",
                f"反电势幅值不平衡 {result.bemf_imbalance_pct:.2f}%",
            ])
        QMessageBox.information(
            self,
            "CW + CCW 正反双向磁滞解耦结果",
            "\n".join(lines),
        )

    def _render_tab1(self, frame: WaveformFrame, res: DspResult) -> None:
        # 仅绘制前 3 个电周期（约 1500 点以内）确保画面清晰且丝滑
        pts_show = min(len(frame.u_a), max(300, int(frame.sample_rate_hz / max(res.elec_freq_hz, 5.0) * 2.5)))
        self._render_raw(frame, pts_show)
        self.plt_clarke.clear()
        if res.u_alpha is not None and res.u_beta is not None:
            self.plt_clarke.plot(res.u_alpha, res.u_beta, pen=pg.mkPen("#38bdf8", width=2))
            self.plt_clarke.setTitle(
                f"Clarke 轨迹圆 (圆度 {res.clarke_roundness_pct:.1f}% | Ke≈{res.ke_v_per_krpm:.3f} V/krpm)"
            )

        self.plt_dq.clear()
        if res.mech_theta_deg is not None and res.hd_trace is not None:
            order = np.argsort(res.mech_theta_deg)
            self.plt_dq.plot(
                res.mech_theta_deg[order], res.hd_trace[order], pen=pg.mkPen("#10b981", width=1.8), name="Hd"
            )
            self.plt_dq.plot(
                res.mech_theta_deg[order], res.hq_trace[order], pen=pg.mkPen("#f59e0b", width=1.8), name="Hq"
            )

    def _render_raw(self, frame: WaveformFrame, pts_show: int) -> None:
        t_ms = np.arange(pts_show) / frame.sample_rate_hz * 1000.0

        self.plt_bemf.clear()
        self.plt_bemf.plot(t_ms, frame.u_a[:pts_show], pen=pg.mkPen("#f87171", width=2), name="Ua")
        self.plt_bemf.plot(t_ms, frame.u_b[:pts_show], pen=pg.mkPen("#4ade80", width=2), name="Ub")
        self.plt_bemf.plot(t_ms, frame.u_c[:pts_show], pen=pg.mkPen("#60a5fa", width=2), name="Uc")

        self.plt_hall.clear()
        self.plt_hall.plot(t_ms, frame.h_a[:pts_show] * 0.8 + 4.0, pen=pg.mkPen("#f87171", width=2.2))
        self.plt_hall.plot(t_ms, frame.h_b[:pts_show] * 0.8 + 2.0, pen=pg.mkPen("#4ade80", width=2.2))
        self.plt_hall.plot(t_ms, frame.h_c[:pts_show] * 0.8 + 0.0, pen=pg.mkPen("#60a5fa", width=2.2))
        if len(t_ms) > 1:
            for pos, cursor, follower in zip((0.25, 0.55), self._scope_cursors, self._hall_cursors):
                cursor.setBounds((0, t_ms[-1]))
                if not 0 < cursor.value() < t_ms[-1]:
                    cursor.setValue(t_ms[-1] * pos)
                self.plt_bemf.addItem(cursor, ignoreBounds=True)
                self.plt_hall.addItem(follower, ignoreBounds=True)
            self._update_cursors()

    def _update_cursors(self) -> None:
        positions = [cursor.value() for cursor in self._scope_cursors]
        for follower, position in zip(self._hall_cursors, positions):
            follower.setValue(position)
        dt_ms = abs(positions[1] - positions[0])
        electrical = "—"
        if self.last_res is not None:
            electrical = f"{dt_ms * self.last_res.elec_freq_hz * 0.36:.2f}°"
        self.lbl_cursor.setText(f"双游标   Δt {dt_ms * 1000:.1f} μs   ·   Δθe {electrical}")

    def show_raw_reading(self, frame: WaveformFrame, reason: str) -> None:
        self.last_frame, self.last_res = frame, None
        self.lbl_rd_summary.setText(f"[{frame.source_label}]  {reason}")
        self.lbl_diag_metrics.setText(reason)
        self.txt_root_cause.setPlainText(reason)
        self._render_raw(frame, len(frame.u_a))
        for plot in (self.plt_clarke, self.plt_dq, self.plt_sectors, self.plt_poles, self.plt_fft):
            plot.clear()

    def _render_tab2(self, res: DspResult) -> None:
        da, db_v, dc = res.duty_cycles_pct
        pa, pb, pc = res.phase_centers_deg
        iab, ibc, ica = res.inter_phase_deg
        peaks = " / ".join(f"{peak:.4f}" for peak in res.bemf_peak_v)
        self.lbl_diag_metrics.setText(
            f"反电势 Ua / Ub / Uc 峰值 {peaks} V · 幅值不平衡 {res.bemf_imbalance_pct:.2f}%（提示上限 {self.recipe.bemf_imbalance_limit_pct:.2f}%）\n"
            f"实测占空比 :  H_A = {da:6.2f}%   |   H_B = {db_v:6.2f}%   |   H_C = {dc:6.2f}%   (规范: {self.recipe.duty_limit_pct[0]:g}%~{self.recipe.duty_limit_pct[1]:g}%)\n"
            f"各相中心角 :  A相 = {pa:+6.2f}°   |   B相 = {pb:+6.2f}°   |   C相 = {pc:+6.2f}°   |   合成 Clarke-Park 角 = {res.park_angle_deg:+.3f}°\n"
            f"相间互差角 :  AB  = {iab:6.2f}°   |   BC  = {ibc:6.2f}°   |   CA  = {ica:6.2f}°   (理想 120.00°，允许 ±{self.recipe.inter_phase_tol_deg:.1f}°)"
        )

        self.plt_sectors.clear()
        if res.sector_widths_deg:
            labels = list(res.sector_widths_deg.keys())
            widths = [res.sector_widths_deg[k] for k in labels]
            xs = np.arange(len(labels))
            bg = pg.BarGraphItem(x=xs, height=widths, width=0.55, brush="#38bdf8")
            self.plt_sectors.addItem(bg)
            self.plt_sectors.addLine(y=60.0, pen=pg.mkPen("#10b981", width=2, style=Qt.DashLine))
            ax = self.plt_sectors.getAxis("bottom")
            ax.setTicks([list(zip(xs, labels))])

        self.plt_poles.clear()
        if res.per_pole_angles_deg:
            p_cnt = len(res.per_pole_angles_deg)
            xs_p = np.arange(p_cnt)
            p_labels = [f"极对 #{i+1}" for i in range(p_cnt)]
            bg_p = pg.BarGraphItem(x=xs_p, height=res.per_pole_angles_deg, width=0.45, brush="#10b981")
            self.plt_poles.addItem(bg_p)
            self.plt_poles.addLine(y=self.recipe.target_angle_deg, pen=pg.mkPen("#f59e0b", width=2, style=Qt.DashLine))
            self.plt_poles.getAxis("bottom").setTicks([list(zip(xs_p, p_labels))])

        self.txt_root_cause.setPlainText("【自动物理根因诊断结论】\n• " + "\n• ".join(res.root_cause_hints))

    def _render_tab3_fft(self, res: DspResult) -> None:
        self.plt_fft.clear()
        if res.fft_freqs_hz is not None and res.fft_bemf_mag is not None:
            self.plt_fft.plot(
                res.fft_freqs_hz, res.fft_bemf_mag, pen=pg.mkPen("#f87171", width=2), name="反电势 Ua 频谱(V)"
            )
            self.plt_fft.plot(
                res.fft_freqs_hz, res.fft_hall_mag, pen=pg.mkPen("#38bdf8", width=1.6), name="霍尔 H_A 频谱"
            )
            self.plt_fft.setTitle(f"反电势与霍尔 FFT 频谱 (反电势 THD = {res.bemf_thd_pct:.2f}%)")

    def refresh_springback_plot(self) -> None:
        pairs = self.db.fetch_springback_pairs(self.recipe.model_code)
        self.plt_spring.clear()
        if not pairs:
            self.lbl_spring_fit.setText(f"[{self.recipe.model_code}] 暂无历史分度记录，请先在生产大屏跑几轮自动闭环。")
            return
        cmds = np.array([p[0] for p in pairs])
        moved = np.array([p[1] for p in pairs])
        self.plt_spring.plot(cmds, moved, pen=None, symbol="o", symbolBrush="#38bdf8", symbolSize=8)
        # 参考 1:1 无回弹理想线
        lim = max(float(np.max(np.abs(cmds))), 1.0)
        self.plt_spring.plot([-lim, lim], [-lim, lim], pen=pg.mkPen("#64748b", style=Qt.DashLine))
        ratios = np.abs(cmds) / np.maximum(np.abs(moved), 0.05)
        est_k = float(np.median(ratios))
        self.lbl_spring_fit.setText(
            f"[{self.recipe.model_code}] 共 {len(pairs)} 次夹爪分度样本  |  实测中位回弹倍率 K_spring ≈ {est_k:.2f}"
        )

    def refresh_spc_plot(self) -> None:
        rows = self.db.fetch_recent_records(limit=500, model_code=self.recipe.model_code, real_only=True)
        passed_angs = [float(r["final_park_deg"]) for r in rows if r["result_status"] == "PASS"]
        self.plt_spc.clear()
        lsl = self.recipe.target_angle_deg - self.recipe.pass_tolerance_deg
        usl = self.recipe.target_angle_deg + self.recipe.pass_tolerance_deg
        self.plt_spc.addLine(x=lsl, pen=pg.mkPen("#ef4444", width=2, style=Qt.DashLine))
        self.plt_spc.addLine(x=self.recipe.target_angle_deg, pen=pg.mkPen("#10b981", width=2.5))
        self.plt_spc.addLine(x=usl, pen=pg.mkPen("#ef4444", width=2, style=Qt.DashLine))

        if len(passed_angs) < 2:
            self.lbl_spc_kpi.setText(f"[{self.recipe.model_code}] 合格样本数 ({len(passed_angs)}) 不足 2 台，待积累后计算 CPK")
            return

        arr = np.array(passed_angs)
        mean_v = float(np.mean(arr))
        std_v = max(float(np.std(arr, ddof=1)), 1e-4)
        cp = (usl - lsl) / (6.0 * std_v)
        cpk = min(usl - mean_v, mean_v - lsl) / (3.0 * std_v)

        hist, edges = np.histogram(arr, bins=min(15, max(5, len(arr) // 2)))
        centers = 0.5 * (edges[:-1] + edges[1:])
        width = (edges[1] - edges[0]) * 0.82
        self.plt_spc.addItem(pg.BarGraphItem(x=centers, height=hist, width=width, brush="#10b981"))
        self.lbl_spc_kpi.setText(
            f"[{self.recipe.model_code}] 样本 N={len(arr)}  |  均值={mean_v:+.3f}°  |  标准差σ={std_v:.3f}°  |  Cp={cp:.2f}  |  Cpk={cpk:.2f}"
        )

    def _on_tab_changed(self, idx: int) -> None:
        if idx == 2:
            self.refresh_springback_plot()
        elif idx == 4:
            self.refresh_spc_plot()

    def _save_current_waveform(self) -> None:
        if self.last_frame is None:
            QMessageBox.information(self, "保存提示", "当前尚无采集到的波形帧，请先执行一次采集。")
            return
        out = save_waveform_npz(
            self.last_frame, self.base_dir, self.last_frame.serial_number,
            prefix="RD_MANUAL", model_code=self.recipe.model_code,
        )
        QMessageBox.information(self, "波形已保存", f"六通道波形已压缩保存至:\n{out}")

    def _load_offline_waveform(self) -> None:
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "选择历史波形文件 (.npz / .csv)",
            str(self.base_dir),
            "Waveform Files (*.npz *.csv)",
        )
        if not path_str:
            return
        try:
            frame = load_waveform_file(Path(path_str))
            frame.source_label = f"文件回放 · {Path(path_str).name}"
            reading = analyze_reading(frame, self.recipe, self.cfg_mgr.settings["labjack"], details=True)
            self.displaying_file = True
            if reading.result is None or not reading.result.angle_valid:
                self.show_raw_reading(frame, reading.analysis_note)
            else:
                self.on_measurement(frame, reading.result, [])
        except Exception as exc:
            QMessageBox.critical(self, "波形加载失败", str(exc))

    @Slot()
    def _load_offline_bidirectional(self) -> None:
        if self._closing or self._offline_worker is not None:
            return
        waveforms = self.base_dir / "data" / "ng_waveforms"
        start_dir = waveforms if waveforms.is_dir() else self.base_dir
        cw_path, _ = QFileDialog.getOpenFileName(
            self, "选择 CW 正转波形", str(start_dir), "NPZ 波形 (*.npz)",
        )
        if not cw_path:
            return
        ccw_path, _ = QFileDialog.getOpenFileName(
            self, "选择 CCW 反转波形", str(Path(cw_path).parent), "NPZ 波形 (*.npz)",
        )
        if not ccw_path:
            return

        worker = BidirectionalAnalysisWorker(
            Path(cw_path), Path(ccw_path), self.recipe, self.cfg_mgr.settings["labjack"], self,
        )
        worker.analyzed.connect(self.on_bidir_result)
        worker.failed.connect(self._on_offline_error)
        worker.finished.connect(self._offline_analysis_finished)
        self._offline_worker = worker
        self.btn_offline_bidir.setEnabled(False)
        worker.start()
        self.activity_changed.emit()

    @Slot(str)
    def _on_offline_error(self, message: str) -> None:
        if not self._closing:
            QMessageBox.critical(self, "双向波形解算失败", message)

    @Slot()
    def _offline_analysis_finished(self) -> None:
        worker, self._offline_worker = self._offline_worker, None
        worker.deleteLater()
        self.btn_offline_bidir.setEnabled(not self._closing)
        self.activity_changed.emit()

    @property
    def busy(self) -> bool:
        return self._offline_worker is not None

    def begin_close(self) -> None:
        self._closing = True
        self.btn_offline_bidir.setEnabled(False)

    def wait_for_io(self) -> None:
        if self._offline_worker is not None:
            self._offline_worker.wait()

    def _on_import_current_sheet(self) -> None:
        default_dir = str(self.base_dir.parent)
        path_str, _ = QFileDialog.getOpenFileName(
            self,
            "选择后道 CW/CCW 空载电流测试表",
            default_dir,
            "Excel / CSV Files (*.xls *.xlsx *.csv)",
        )
        if not path_str:
            return
        try:
            lookup = self.db.build_barcode_angle_lookup()
            samples = load_current_test_file(Path(path_str), db_angle_lookup=lookup)
            fit = fit_optimal_target_angle(samples)
            self._last_fit_opt_deg = fit.optimal_target_deg
            self.btn_apply_opt.setEnabled(True)

            self.plt_reg.clear()
            xs = np.array([s.angle_deg for s in fit.rows])
            ys = np.array([s.diff_ma for s in fit.rows])
            self.plt_reg.plot(xs, ys, pen=None, symbol="o", symbolBrush="#38bdf8", symbolSize=9)

            x_line = np.linspace(float(np.min(xs)) - 0.5, float(np.max(xs)) + 0.5, 100)
            y_line = fit.slope_ma_per_deg * x_line + fit.intercept_ma
            self.plt_reg.plot(x_line, y_line, pen=pg.mkPen("#f59e0b", width=2.5))
            self.plt_reg.addLine(y=0.0, pen=pg.mkPen("#64748b", style=Qt.DashLine))
            self.plt_reg.addLine(x=fit.optimal_target_deg, pen=pg.mkPen("#10b981", width=2.5, style=Qt.DashLine))

            self.lbl_reg_info.setText(
                f"✅ 已导入 {Path(path_str).name} (共 {len(fit.rows)} 台有效样机)\n"
                f"• 回归方程: ΔI(mA) = {fit.slope_ma_per_deg:+.3f} × θ + ({fit.intercept_ma:+.3f})  |  相关系数 r = {fit.corr_r:.3f} (R²={fit.r_squared:.3f})\n"
                f"★ 正反转电流完全相等 (ΔI = 0) 的最优单向目标角 = {fit.optimal_target_deg:+.3f}°"
            )
        except Exception as exc:
            QMessageBox.critical(self, "导入拟合失败", str(exc))

    def _apply_fitted_angle_to_form(self) -> None:
        if self._last_fit_opt_deg is not None:
            self.spn_target_deg.setValue(round(self._last_fit_opt_deg, 3))
            QMessageBox.information(
                self,
                "已填入目标角",
                f"已将回归最优角 {self._last_fit_opt_deg:+.3f}° 填入右侧配方，确认无误后请点击【保存并发布当前机型配方】。",
            )

    def _save_recipe_from_form(self) -> None:
        code = self.edt_model_code.text().strip()
        if not code:
            QMessageBox.warning(self, "校验提示", "机型编码不能为空！")
            return
        duty_limit = (self.spn_duty_min.value(), self.spn_duty_max.value())
        if duty_limit[0] > duty_limit[1]:
            QMessageBox.warning(self, "占空比范围无效", "占空比下限须小于或等于上限。")
            return
        rpm = self.spn_servo_rpm.value()
        rpm_window = self.recipe.rpm_stable_window
        if rpm != self.recipe.servo_target_rpm:
            rpm_window = (rpm - 150.0, rpm + 150.0)
        new_rec = replace(
            self.recipe,
            model_code=code,
            barcode_prefix=self.edt_bc_prefix.text().strip() or code,
            description=self.edt_desc.text().strip(),
            pole_pairs=int(self.spn_poles.value()),
            nominal_hall_shift_deg=self.spn_nominal_hall_shift.value(),
            ain_range_v=float(self.cmb_ain_range.currentText()),
            servo_target_rpm=rpm,
            rpm_stable_window=rpm_window,
            target_angle_deg=float(self.spn_target_deg.value()),
            pass_tolerance_deg=float(self.spn_tol_deg.value()),
            max_adjust_iterations=int(self.spn_max_iter.value()),
            springback_gain=float(self.spn_spring.value()),
            deadband_mech_deg=float(self.spn_deadband.value()),
            duty_limit_pct=duty_limit,
            inter_phase_tol_deg=self.spn_inter_phase_tol.value(),
            bemf_imbalance_limit_pct=self.spn_bemf_imbalance_limit.value(),
            approved_by="研发工程师",
        )
        saved_path = self.cfg_mgr.save_recipe(new_rec, bump_version=True)
        self.db.log_audit("RD_ENGINEER", "SAVE_RECIPE", code, f"target={new_rec.target_angle_deg:.3f}")
        self.on_recipe_saved(new_rec)
        QMessageBox.information(self, "配方保存成功", f"机型 [{code}] 配方 (v{new_rec.recipe_version}) 已发布并生效！\n路径: {saved_path}")
