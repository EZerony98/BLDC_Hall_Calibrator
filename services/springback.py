# -*- coding: utf-8 -*-
"""
夹爪锁磁钢 + 伺服轴旋转过盈分度的【自适应回弹前馈补偿器】
支持:
  1. 极对数折算: Δθ_mech = Δθ_elec / P
  2. 首轮经验回弹前馈 + 静摩擦起滑死区补偿
  3. 次轮基于实测滑移率的在线刚度自适应修正 (1~2 步快速命中绿区)
  4. 首轮微步方向反接保护 (防止伺服极性配反导致越调越偏)
"""

from typing import List
from models.calibration import IterationStep, MotorRecipe


class DirectionReversedAlarm(RuntimeError):
    """当检测到伺服调角方向与角度减小方向相反时抛出急停告警"""


class SpringbackCompensator:
    def __init__(self, recipe: MotorRecipe, polarity: int = 1):
        self.recipe = recipe
        self.polarity = 1 if polarity >= 0 else -1
        self.history: List[IterationStep] = []
        self._estimated_eff_ratio: float = 1.0 / max(recipe.springback_gain, 0.5)

    def reset(self, recipe: MotorRecipe, polarity: int = 1) -> None:
        self.recipe = recipe
        self.polarity = 1 if polarity >= 0 else -1
        self.history.clear()
        self._estimated_eff_ratio = 1.0 / max(recipe.springback_gain, 0.5)

    def compute_next_mech_step(self, iter_no: int, park_angle_deg: float, delta_elec_deg: float) -> float:
        """
        输入当前轮实测相量电角度与剩余电角度偏差 delta_elec_deg = target - park_angle,
        返回应发给欧姆龙 NX1P2 的伺服轴旋转机械角度 g_PC_AdjustMechDeg (°)。
        """
        pole_pairs = max(1, self.recipe.pole_pairs)
        net_mech_needed = delta_elec_deg / float(pole_pairs)

        # 若已有上一轮分度历史，先核对上一轮实际滑移量并更新当前电机过盈刚度
        if self.history:
            prev = self.history[-1]
            prev_cmd_signed = prev.cmd_mech_deg * self.polarity
            actual_moved_elec = park_angle_deg - prev.measured_park_deg
            actual_moved_mech = actual_moved_elec / float(pole_pairs)
            prev.actual_moved_mech_deg = actual_moved_mech

            # 防呆保护：若上一轮发出了显著调整指令 (>=0.5°)，结果偏差不仅没减小反而反向跑偏 >0.35°
            if abs(prev_cmd_signed) >= 0.50:
                if prev_cmd_signed * actual_moved_mech < -0.25:
                    raise DirectionReversedAlarm(
                        f"伺服调角方向反接报警！指令转 {prev.cmd_mech_deg:+.2f}°，实测磁钢反向移动 {actual_moved_mech:+.2f}°。"
                        "请检查 config/process.json 中 adjust_dir_polarity 或 PLC 伺服转向定义！"
                    )
                raw_ratio = abs(actual_moved_mech) / abs(prev_cmd_signed)
                # 限制在线学习滑移率范围 [0.40, 1.35]，防止单次噪声引起除零或剧烈超调
                clamped_ratio = max(0.40, min(1.35, raw_ratio))
                self._estimated_eff_ratio = 0.35 * self._estimated_eff_ratio + 0.65 * clamped_ratio

        if abs(delta_elec_deg) <= self.recipe.pass_tolerance_deg:
            step_rec = IterationStep(
                iter_no=iter_no,
                measured_park_deg=park_angle_deg,
                delta_elec_deg=delta_elec_deg,
                cmd_mech_deg=0.0,
            )
            self.history.append(step_rec)
            return 0.0

        sign = 1.0 if net_mech_needed >= 0 else -1.0
        gain = 1.0 / max(self._estimated_eff_ratio, 0.40)
        raw_mag = gain * abs(net_mech_needed) + self.recipe.deadband_mech_deg
        clamped_mag = min(raw_mag, self.recipe.max_single_step_mech_deg)
        cmd_mech_deg = round(self.polarity * sign * clamped_mag, 3)

        step_rec = IterationStep(
            iter_no=iter_no,
            measured_park_deg=park_angle_deg,
            delta_elec_deg=delta_elec_deg,
            cmd_mech_deg=cmd_mech_deg,
        )
        self.history.append(step_rec)
        return cmd_mech_deg
