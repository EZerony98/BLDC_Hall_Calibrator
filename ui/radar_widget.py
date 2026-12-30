# -*- coding: utf-8 -*-
"""
超大尺寸 Clarke-Park 同步相量收敛雷达盘控件 (QPainter 抗锯齿矢量渲染)
特性:
  - 仅展示唯一主判据: Clarke-Park 同步相量角
  - 顶部 12 点钟方向为绿色合格公差扇区 (±tol，8 倍微角视觉放大刻度 -6° ~ +6°)
  - 支持展示当前电机多轮夹爪伺服分度的历史收敛轨迹 (#0 初测 -> #1 修调 -> #2 命中)
"""

import math
from typing import List, Optional

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import QSizePolicy, QWidget

from models.calibration import DspResult, IterationStep, MotorRecipe


class ClarkeParkRadarWidget(QWidget):
    VISUAL_GAIN = 8.0  # 微角度放大 8 倍显示，0.1° 偏差清晰可辨

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(460, 460)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.automatic = False

        self.recipe: Optional[MotorRecipe] = None
        self.result: Optional[DspResult] = None
        self.iterations: List[IterationStep] = []

    def update_state(
        self,
        recipe: MotorRecipe,
        result: Optional[DspResult] = None,
        iterations: Optional[List[IterationStep]] = None,
    ) -> None:
        self.recipe = recipe
        self.result = result
        self.iterations = iterations if iterations is not None else []
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        w = float(self.width())
        h = float(self.height())
        p.fillRect(QRectF(0, 0, w, h), QColor("#080c14"))

        cx = w * 0.5
        cy = h * 0.52
        radius = min(w * 0.40, h * 0.40, cy - 49, h - cy - 46)

        target_deg = self.recipe.target_angle_deg if self.recipe else 2.02
        tol_deg = self.recipe.pass_tolerance_deg if self.recipe else 0.25
        if self.result and self.result.direction < 0:
            target_deg = -target_deg

        # 1. 绘制高对比同心圆雷达环与正交十字轴
        for idx, ratio in enumerate((0.25, 0.50, 0.75, 1.0)):
            r = radius * ratio
            pen = QPen(QColor("#334866" if idx == 3 else "#1a273b"), 2.2 if idx == 3 else 1.2)
            p.setPen(pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(QPointF(cx, cy), r, r)

        p.setPen(QPen(QColor("#293b56"), 1.6))
        p.drawLine(QPointF(cx - radius - 22, cy), QPointF(cx + radius + 22, cy))
        p.drawLine(QPointF(cx, cy - radius - 22), QPointF(cx, cy + radius + 22))

        # 2. 绘制顶部 12 点钟方向的绿色合格公差扇区
        is_pass = bool(self.result and self.result.is_pass)
        tol_vis_deg = tol_deg * self.VISUAL_GAIN
        rect_outer = QRectF(cx - radius, cy - radius, radius * 2, radius * 2)
        p.setPen(QPen(QColor("#10b981"), 2.0, Qt.DashLine))
        p.setBrush(QColor(16, 185, 129, 72 if is_pass else 38))
        # Qt drawPie 角度单位为 1/16 度，3 点钟为 0°，12 点钟为 90°
        start_16 = int(round((90.0 - tol_vis_deg) * 16))
        span_16 = int(round((2.0 * tol_vis_deg) * 16))
        p.drawPie(rect_outer, start_16, span_16)

        # 3. 绘制顶部 -6° ~ +6° 视觉放大刻度环
        font_tick = QFont("Microsoft YaHei", 9, QFont.Bold)
        p.setFont(font_tick)
        for half_step in range(-12, 13):
            deg = half_step * 0.5
            rad = -math.pi / 2.0 + math.radians(deg * self.VISUAL_GAIN)
            is_int = half_step % 2 == 0
            r_in = radius - (15 if is_int else 8)
            p1 = QPointF(cx + r_in * math.cos(rad), cy + r_in * math.sin(rad))
            p2 = QPointF(cx + radius * math.cos(rad), cy + radius * math.sin(rad))
            col = QColor("#10b981") if half_step == 0 else QColor("#64748b" if is_int else "#334155")
            p.setPen(QPen(col, 2.8 if half_step == 0 else (1.8 if is_int else 1.0)))
            p.drawLine(p1, p2)

            show_label = is_int and (radius >= 125 or half_step % 4 == 0)
            if show_label:
                r_txt = radius + (37 if half_step == 0 else 21)
                tx = cx + r_txt * math.cos(rad)
                ty = cy + r_txt * math.sin(rad)
                lbl = f"目标({target_deg:+.2f}°)" if half_step == 0 else f"{int(deg):+d}°"
                p.setPen(col)
                p.drawText(QRectF(tx - 58, ty - 12, 116, 24), Qt.AlignCenter, lbl)

        # 轴标注
        p.setPen(QColor("#64748b"))
        p.setFont(QFont("Microsoft YaHei", 9))
        p.drawText(QRectF(cx + radius - 145, cy + 6, 150, 22), Qt.AlignRight, "d 轴 (横向误差分量)")
        p.drawText(QRectF(cx + 8, cy + radius - 26, 150, 22), Qt.AlignLeft, "q 轴 (反电势主轴)")

        if self.result is None or not self.result.angle_valid:
            p.setPen(QColor("#94a3b8"))
            p.setFont(QFont("Microsoft YaHei", 13, QFont.Bold))
            note = "等待有效测角帧" if self.result is None else "信号异常 · 角度不可用"
            p.drawText(QRectF(0, cy - 20, w, 40), Qt.AlignCenter, note)
            p.end()
            return

        # 4. 绘制前序迭代的历史虚影落点 (#0 -> #1 -> ...)
        prev_pts: List[QPointF] = []
        for idx, step in enumerate(self.iterations[:-1]):
            err_i = max(-8.5, min(8.5, step.measured_park_deg - target_deg))
            rad_i = -math.pi / 2.0 + math.radians(err_i * self.VISUAL_GAIN)
            r_pt = radius * (0.62 + 0.06 * min(idx, 3))
            pt = QPointF(cx + r_pt * math.cos(rad_i), cy + r_pt * math.sin(rad_i))
            prev_pts.append(pt)
            p.setPen(QPen(QColor("#38bdf8"), 1.5, Qt.DashLine))
            p.setBrush(QColor(56, 189, 248, 80))
            p.drawEllipse(pt, 8, 8)
            p.setPen(QColor("#bae6fd"))
            p.setFont(QFont("Consolas", 8, QFont.Bold))
            p.drawText(QRectF(pt.x() - 18, pt.y() - 22, 36, 16), Qt.AlignCenter, f"#{step.iter_no}")

        # 5. 绘制最新 Clarke-Park 同步相量主指针
        err_deg = self.result.park_angle_deg - target_deg
        clamped_err = max(-8.5, min(8.5, err_deg))
        vec_rad = -math.pi / 2.0 + math.radians(clamped_err * self.VISUAL_GAIN)
        vec_len = radius * 0.90
        vx = cx + vec_len * math.cos(vec_rad)
        vy = cy + vec_len * math.sin(vec_rad)
        tip = QPointF(vx, vy)

        if prev_pts:
            p.setPen(QPen(QColor(56, 189, 248, 120), 2.0, Qt.DotLine))
            for a_pt, b_pt in zip(prev_pts, prev_pts[1:] + [tip]):
                p.drawLine(a_pt, b_pt)

        if not self.result.incoming_ok:
            needle_col = QColor("#ef4444")
        elif self.result.is_pass:
            needle_col = QColor("#10b981")
        elif abs(self.result.delta_elec_deg) > 1.5:
            needle_col = QColor("#ef4444")
        else:
            needle_col = QColor("#f59e0b")

        # 投影虚线
        p.setPen(QPen(QColor(56, 189, 248, 70), 1.5, Qt.DashLine))
        p.drawLine(tip, QPointF(cx, vy))
        p.drawLine(tip, QPointF(vx, cy))

        # 主相量粗针与箭头
        p.setPen(QPen(needle_col, 6.0, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(cx, cy), tip)

        head_len = 20.0
        p_left = QPointF(
            vx - head_len * math.cos(vec_rad - 0.38),
            vy - head_len * math.sin(vec_rad - 0.38),
        )
        p_right = QPointF(
            vx - head_len * math.cos(vec_rad + 0.38),
            vy - head_len * math.sin(vec_rad + 0.38),
        )
        p.setPen(Qt.NoPen)
        p.setBrush(needle_col)
        p.drawPolygon(QPolygonF([tip, p_left, p_right]))

        # 中心转轴圆盘
        p.setPen(QPen(needle_col, 3.5))
        p.setBrush(QColor("#0f172a"))
        p.drawEllipse(QPointF(cx, cy), 13, 13)

        # 6. 盘内中心引导文字
        p.setFont(QFont("Microsoft YaHei", 13, QFont.Bold))
        if not self.result.incoming_ok:
            p.setPen(QColor("#ef4444"))
            p.drawText(QRectF(0, cy - radius * 0.42, w, 32), Qt.AlignCenter, "✘ 来料参数越限 — 已拦截")
        elif self.result.is_pass:
            p.setPen(QColor("#10b981"))
            note = "✔ 已命中合格扇区 · 可锁紧下料" if self.automatic else "✔ 本帧角度在公差内"
            p.drawText(QRectF(0, cy - radius * 0.42, w, 32), Qt.AlignCenter, note)
        else:
            p.setPen(QColor("#38bdf8"))
            d_m = self.result.delta_net_mech_deg
            rot = "顺时针" if d_m >= 0 else "逆时针"
            note = f"待伺服轴{rot}修调 {abs(d_m):.2f}° (机械角)" if self.automatic else f"机械角偏差 {d_m:+.2f}°"
            p.drawText(
                QRectF(0, cy - radius * 0.42, w, 32),
                Qt.AlignCenter,
                note,
            )

        # 底部状态摘要
        p.setFont(QFont("Microsoft YaHei", 10, QFont.Bold))
        angle_summary = f"Clarke-Park 相量角: {self.result.park_angle_deg:+.2f}°  |  转速: {self.result.rpm_mech:.0f} RPM"
        error_summary = f"残余电角 Δθ: {self.result.delta_elec_deg:+.2f}° (公差 ±{tol_deg:.2f}°)"
        metrics = p.fontMetrics()
        one_line = metrics.horizontalAdvance(angle_summary) + metrics.horizontalAdvance(error_summary) + 48 <= w
        line_height = metrics.height() + 2
        footer = QRectF(12, h - 8 - line_height, w - 24, line_height)
        p.setPen(QColor("#cbd5e1"))
        p.drawText(
            footer if one_line else footer.translated(0, -line_height),
            Qt.AlignLeft | Qt.AlignVCenter, angle_summary,
        )
        p.setPen(needle_col)
        p.drawText(footer, (Qt.AlignRight if one_line else Qt.AlignLeft) | Qt.AlignVCenter, error_summary)
        p.end()
