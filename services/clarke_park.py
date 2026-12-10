# -*- coding: utf-8 -*-
"""
抗占空比偏差 Clarke-Park 同步相量核心解算器 + 研发全维诊断分解
生产端与研发端 100% 同源调用本模块。
"""

import math
from typing import Dict, List, Tuple
import numpy as np

from models.calibration import BemfAngleReference, DspResult, MotorRecipe, WaveformFrame


def wrap_deg(angle_deg: float) -> float:
    """将角度归一化至 (-180°, +180°]"""
    return ((angle_deg + 180.0) % 360.0) - 180.0


def _clarke(u: np.ndarray, v: np.ndarray, w: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    alpha = (2.0 / 3.0) * (u - 0.5 * v - 0.5 * w)
    beta = (1.0 / math.sqrt(3.0)) * (v - w)
    return alpha, beta


def analyze_frame(
    frame: WaveformFrame,
    recipe: MotorRecipe,
    labjack_cfg: dict,
    include_rd_details: bool = True,
) -> DspResult:
    fs = float(frame.sample_rate_hz)
    n_samples = len(frame.u_a)
    if n_samples < 64:
        raise ValueError("采样点数过少，无法进行相量解算。")

    dt = 1.0 / fs
    div_abc = labjack_cfg.get("divider_ratio_abc", [1.0, 1.0, 1.0])
    mux_delay_s = float(labjack_cfg.get("inter_channel_delay_us", 10.0)) * 1e-6
    rc_tau_s = float(labjack_cfg.get("rc_filter_tau_us", 0.0)) * 1e-6

    # 1. 分压还原 + 去直流零飘 + SAR ADC 多路复用微延时对齐
    ua = (frame.u_a - np.mean(frame.u_a)) * float(div_abc[0])
    ub = (frame.u_b - np.mean(frame.u_b)) * float(div_abc[1])
    uc = (frame.u_c - np.mean(frame.u_c)) * float(div_abc[2])

    if mux_delay_s > 0.0:
        t_axis = np.arange(n_samples) * dt
        ub = np.interp(t_axis, t_axis + 1.0 * mux_delay_s, ub)
        uc = np.interp(t_axis, t_axis + 2.0 * mux_delay_s, uc)

    peak_a = float(np.percentile(np.abs(ua), 98))
    peak_b = float(np.percentile(np.abs(ub), 98))
    peak_c = float(np.percentile(np.abs(uc), 98))
    bemf_peaks = (peak_a, peak_b, peak_c)
    min_peak = min(bemf_peaks)
    mean_peak = sum(bemf_peaks) / 3.0
    bemf_ok = min_peak > 0.03
    imbalance = 100.0 * (max(bemf_peaks) - min_peak) / mean_peak if mean_peak > 0.0 else 0.0
    bemf_bal_ok = imbalance <= recipe.bemf_imbalance_limit_pct

    # 2. 反电势 Clarke 变换（天然抵消三相共模电压干扰）
    # 对于空间对称三相 Ua=sin(θ), Ub=sin(θ-120°), Uc=sin(θ-240°): U_alpha=sin(θ), -U_beta=cos(θ) 恒成立
    u_alpha, u_beta = _clarke(ua, ub, uc)
    reference_alpha, reference_beta = u_alpha, u_beta
    angle_reference = recipe.bemf_angle_reference or frame.bemf_angle_reference
    if angle_reference is BemfAngleReference.NI_LINE_VOLTAGE:
        # 先还原并对齐各相，再按旧 NI 差分接线的通道顺序取线电压。
        reference_alpha, reference_beta = _clarke(uc - ua, ua - ub, ub - uc)

    phi_full_raw = np.unwrap(np.arctan2(reference_alpha, -reference_beta))
    total_span_rad_raw = float(phi_full_raw[-1] - phi_full_raw[0])
    direction = 1 if total_span_rad_raw >= 0 else -1
    # 同一转子位置的反电势在反向时翻相，拓扑基准随之转过 180°。
    effective_shift_deg = wrap_deg(recipe.nominal_hall_shift_deg + (180.0 if direction < 0 else 0.0))

    # 对全段展开空间相位施加 1/6 电周期对称零相移滤波，精确陷波滤除反电势 5/7 次谐波脉动与 ADC 白噪声
    est_cycles = max(1.0, abs(total_span_rad_raw) / (2.0 * math.pi))
    pts_sixth = max(3, int(round((n_samples / est_cycles) / 6.0)))
    if pts_sixth % 2 == 0:
        pts_sixth += 1
    if n_samples > pts_sixth * 3:
        pad = pts_sixth // 2
        sl_l = (phi_full_raw[min(10, n_samples - 1)] - phi_full_raw[0]) / max(1, min(10, n_samples - 1))
        sl_r = (phi_full_raw[-1] - phi_full_raw[max(0, n_samples - 11)]) / max(1, min(10, n_samples - 1))
        ext = np.concatenate(
            [
                phi_full_raw[0] - sl_l * np.arange(pad, 0, -1),
                phi_full_raw,
                phi_full_raw[-1] + sl_r * np.arange(1, pad + 1),
            ]
        )
        phi_full = np.convolve(ext, np.ones(pts_sixth) / pts_sixth, mode="valid")
    else:
        phi_full = phi_full_raw

    total_span_rad = float(phi_full[-1] - phi_full[0])
    abs_span_rad = abs(total_span_rad)

    total_elec_cycles = int(abs_span_rad // (2.0 * math.pi))
    if total_elec_cycles < 1:
        raise ValueError(
            f"采集窗口内不足 1 个电周期（仅转过 {math.degrees(abs_span_rad):.1f}°），请检查伺服是否已启动旋转。"
        )

    pole_pairs = max(1, recipe.pole_pairs)
    mech_cycles = total_elec_cycles // pole_pairs
    if mech_cycles >= 1:
        used_mech_cycles = mech_cycles
        used_elec_cycles = mech_cycles * pole_pairs
    else:
        used_mech_cycles = 0
        used_elec_cycles = total_elec_cycles

    # 精确截取整机械周期（M * P 个电周期）起止区间
    margin_rad = 0.5 * (abs_span_rad - used_elec_cycles * 2.0 * math.pi)
    start_target = phi_full[0] + direction * margin_rad
    end_target = start_target + direction * (used_elec_cycles * 2.0 * math.pi)

    if direction > 0:
        idx_s = int(np.searchsorted(phi_full, start_target))
        idx_e = int(np.searchsorted(phi_full, end_target))
    else:
        idx_s = int(np.searchsorted(-phi_full, -start_target))
        idx_e = int(np.searchsorted(-phi_full, -end_target))
    idx_s = max(1, min(idx_s, n_samples - 5))
    idx_e = max(idx_s + 16, min(idx_e, n_samples - 1))

    ua_w = u_alpha[idx_s : idx_e + 1]
    ub_w = u_beta[idx_s : idx_e + 1]
    th_unw = phi_full[idx_s : idx_e + 1]

    ha_w = (frame.h_a[idx_s : idx_e + 1] > 0.5).astype(float)
    hb_w = (frame.h_b[idx_s : idx_e + 1] > 0.5).astype(float)
    hc_w = (frame.h_c[idx_s : idx_e + 1] > 0.5).astype(float)

    # 梯形积分节点权重 + 首尾亚采样精确边界截断修正
    th_clamped = th_unw.copy()
    th_clamped[0] = start_target
    th_clamped[-1] = end_target
    seg_steps = np.abs(np.diff(th_clamped))
    d_th = np.zeros_like(th_clamped)
    d_th[:-1] += 0.5 * seg_steps
    d_th[1:] += 0.5 * seg_steps
    w_sum = float(np.sum(d_th))
    w = d_th / max(w_sum, 1e-12)

    win_duration_s = (idx_e - idx_s) * dt
    elec_freq_hz = used_elec_cycles / max(win_duration_s, 1e-6)
    rpm_mech = (elec_freq_hz / pole_pairs) * 60.0

    # 调理板 RC 滤波相移自动补偿: 反电势经过一阶 RC 会沿旋转方向滞后 atan(2*pi*fe*tau)
    rc_lag_rad = math.atan(2.0 * math.pi * elec_freq_hz * rc_tau_s) if rc_tau_s > 0 else 0.0
    phi_e = th_unw + direction * rc_lag_rad

    # 3. 实测霍尔角度加权占空比并去均值 + 基波幅值归一化 sin(pi*D)
    # 彻底剥离占空比 ≠ 50% 的 0 次直流分量及三相占空比不等引起的基波幅值不平衡
    d_a = float(np.clip(np.sum(w * ha_w), 0.05, 0.95))
    d_b = float(np.clip(np.sum(w * hb_w), 0.05, 0.95))
    d_c = float(np.clip(np.sum(w * hc_w), 0.05, 0.95))

    ha_z = (ha_w - d_a) * 2.0 / math.sin(math.pi * d_a)
    hb_z = (hb_w - d_b) * 2.0 / math.sin(math.pi * d_b)
    hc_z = (hc_w - d_c) * 2.0 / math.sin(math.pi * d_c)

    # 4. 霍尔空间 Clarke 变换 + 角度域加权同步旋转系 Park 正交积分
    h_alpha = (2.0 / 3.0) * (ha_z - 0.5 * hb_z - 0.5 * hc_z)
    h_beta_pos = -(1.0 / math.sqrt(3.0)) * (hb_z - hc_z)
    h_beta_neg = +(1.0 / math.sqrt(3.0)) * (hb_z - hc_z)

    sin_phi = np.sin(phi_e)
    cos_phi = np.cos(phi_e)

    # 正序相量幅值与逆序相量幅值对比 -> 自动判定霍尔与反电势相序是否接反！
    p_sin = float(np.sum(w * (h_alpha * sin_phi + h_beta_pos * cos_phi)))
    p_cos = float(np.sum(w * (h_alpha * cos_phi - h_beta_pos * sin_phi)))
    pos_seq_mag = math.hypot(p_sin, p_cos)

    n_sin = float(np.sum(w * (h_alpha * sin_phi + h_beta_neg * cos_phi)))
    n_cos = float(np.sum(w * (h_alpha * cos_phi - h_beta_neg * sin_phi)))
    neg_seq_mag = math.hypot(n_sin, n_cos)

    seq_ok = (pos_seq_mag > 0.25) and (pos_seq_mag > neg_seq_mag * 1.8)

    raw_park_lag_deg = math.degrees(math.atan2(-p_cos, p_sin))
    park_angle_deg = wrap_deg(raw_park_lag_deg - effective_shift_deg)

    # 计算各相独立的基波磁中心角（用于来料 120° 贴片对称度检查）
    def _phase_center(hz: np.ndarray, offset_deg: float) -> float:
        ref = phi_e - math.radians(offset_deg)
        s_val = float(np.sum(w * hz * np.sin(ref)))
        c_val = float(np.sum(w * hz * np.cos(ref)))
        return wrap_deg(math.degrees(math.atan2(-c_val, s_val)) - effective_shift_deg)

    ang_a = _phase_center(ha_z, 0.0)
    ang_b = _phase_center(hb_z, 120.0)
    ang_c = _phase_center(hc_z, 240.0)

    ab_deg = 120.0 + wrap_deg(ang_b - ang_a)
    bc_deg = 120.0 + wrap_deg(ang_c - ang_b)
    ca_deg = 120.0 + wrap_deg(ang_a - ang_c)

    # 5. 来料异常自检判定
    duty_min, duty_max = recipe.duty_limit_pct
    duties_pct = (d_a * 100.0, d_b * 100.0, d_c * 100.0)
    duty_ok = all(duty_min <= d <= duty_max for d in duties_pct)
    sym_ok = all(abs(sp - 120.0) <= recipe.inter_phase_tol_deg for sp in (ab_deg, bc_deg, ca_deg))

    ng_reasons: List[str] = []
    if not bemf_ok:
        ng_reasons.append("反电势幅值过低（请检查电机相线接触或调理板）")
    if not seq_ok:
        ng_reasons.append("霍尔相序异常或缺相（正序相量不足，请检查 H_A/B/C 接线顺序）")
    if not duty_ok:
        ng_reasons.append(
            f"霍尔占空比超限 ({duties_pct[0]:.1f}%/{duties_pct[1]:.1f}%/{duties_pct[2]:.1f}%，允许 {duty_min:.0f}%~{duty_max:.0f}%)"
        )
    if not sym_ok:
        ng_reasons.append(
            f"三相贴片互差角超限 ({ab_deg:.1f}°/{bc_deg:.1f}°/{ca_deg:.1f}°，偏离 120°±{recipe.inter_phase_tol_deg:.1f}°)"
        )
    balance_hints: List[str] = []
    if not bemf_bal_ok:
        balance_hints.append(
            f"反电势幅值不平衡 {imbalance:.2f}% 超过 {recipe.bemf_imbalance_limit_pct:.2f}%（提示）"
        )
        ng_reasons.extend(balance_hints)

    incoming_ok = bemf_ok and seq_ok and duty_ok and sym_ok

    target_elec = recipe.target_angle_deg if direction > 0 else -recipe.target_angle_deg
    delta_elec_deg = wrap_deg(target_elec - park_angle_deg)
    delta_net_mech_deg = delta_elec_deg / float(pole_pairs)
    is_pass = incoming_ok and (abs(delta_elec_deg) <= recipe.pass_tolerance_deg)

    res = DspResult(
        direction=direction,
        rpm_mech=rpm_mech,
        elec_freq_hz=elec_freq_hz,
        used_mech_cycles=max(1, used_mech_cycles),
        used_elec_cycles=used_elec_cycles,
        park_angle_deg=park_angle_deg,
        delta_elec_deg=delta_elec_deg,
        delta_net_mech_deg=delta_net_mech_deg,
        is_pass=is_pass,
        incoming_ok=incoming_ok,
        bemf_ok=bemf_ok,
        seq_ok=seq_ok,
        duty_ok=duty_ok,
        sym_ok=sym_ok,
        ng_reasons=ng_reasons,
        bemf_peak_v=bemf_peaks,
        duty_cycles_pct=duties_pct,
        phase_centers_deg=(ang_a, ang_b, ang_c),
        inter_phase_deg=(ab_deg, bc_deg, ca_deg),
        bemf_imbalance_pct=imbalance,
        bemf_bal_ok=bemf_bal_ok,
        root_cause_hints=balance_hints,
    )

    if not include_rd_details:
        return res

    # 6. 研发模式深度诊断分解
    # 6.1 Clarke 轨迹圆度 & 反电势常数 Ke (V_peak / krpm)
    radii = np.hypot(ua_w, ub_w)
    mean_r = float(np.mean(radii))
    std_r = float(np.std(radii))
    res.clarke_roundness_pct = max(0.0, 100.0 * (1.0 - std_r / max(mean_r, 1e-6)))
    res.ke_v_per_krpm = mean_r / max(rpm_mech / 1000.0, 1e-6)

    # 6.2 6 个霍尔换相扇区电角度宽度统计 (对比理想 60.0°)
    codes = (ha_w.astype(int) << 2) | (hb_w.astype(int) << 1) | hc_w.astype(int)
    sector_order = [(5, "101(5)"), (4, "100(4)"), (6, "110(6)"), (2, "010(2)"), (3, "011(3)"), (1, "001(1)")]
    sector_map: Dict[str, float] = {}
    for code_val, label in sector_order:
        sector_map[label] = float(np.sum(w[codes == code_val])) * 360.0
    res.sector_widths_deg = sector_map

    # 6.3 多极电机 (P >= 2) 逐极对独立相量角分析
    per_pole: List[float] = []
    rel_unw = np.abs(th_unw - th_unw[0])
    for p_idx in range(pole_pairs):
        # 聚合所有机械圈中属于第 p_idx 对极的采样点
        elec_idx = np.floor(rel_unw / (2.0 * math.pi)).astype(int)
        mask = (elec_idx % pole_pairs) == p_idx
        if np.any(mask):
            wp = d_th[mask]
            wp = wp / max(float(np.sum(wp)), 1e-12)
            ps = float(np.sum(wp * (h_alpha[mask] * sin_phi[mask] + h_beta_pos[mask] * cos_phi[mask])))
            pc = float(np.sum(wp * (h_alpha[mask] * cos_phi[mask] - h_beta_pos[mask] * sin_phi[mask])))
            per_pole.append(wrap_deg(math.degrees(math.atan2(-pc, ps)) - effective_shift_deg))
    res.per_pole_angles_deg = per_pole

    # 6.4 反电势与霍尔 FFT 频谱与 THD
    n_win = len(ua_w)
    win_func = np.hanning(n_win)
    fft_u = np.abs(np.fft.rfft(ua[idx_s : idx_e + 1] * win_func)) * (2.0 / np.sum(win_func))
    fft_h = np.abs(np.fft.rfft((ha_w - 0.5) * 2.0 * win_func)) * (2.0 / np.sum(win_func))
    freqs = np.fft.rfftfreq(n_win, d=dt)

    max_plot_freq = min(fs * 0.45, max(elec_freq_hz * 12.0, 500.0))
    f_mask = freqs <= max_plot_freq
    res.fft_freqs_hz = freqs[f_mask]
    res.fft_bemf_mag = fft_u[f_mask]
    res.fft_hall_mag = fft_h[f_mask]

    # 计算基波与 2~9 次谐波 THD
    fund_bin = int(round(elec_freq_hz * n_win * dt))
    if 1 <= fund_bin < len(fft_u) - 2:
        f1 = float(np.max(fft_u[max(1, fund_bin - 1) : fund_bin + 2]))
        harm_sq = 0.0
        for h_order in range(2, 10):
            hb_idx = fund_bin * h_order
            if hb_idx + 1 < len(fft_u):
                hk = float(np.max(fft_u[hb_idx - 1 : hb_idx + 2]))
                harm_sq += hk * hk
        res.bemf_thd_pct = 100.0 * math.sqrt(harm_sq) / max(f1, 1e-6)

    # 6.5 降采样绘图轨迹 (最多 1200 点，保证 PyQtGraph 60fps 极速渲染)
    step = max(1, n_win // 1200)
    res.u_alpha = ua_w[::step]
    res.u_beta = ub_w[::step]
    mech_ang_rad = (rel_unw[::step] / pole_pairs) % (2.0 * math.pi)
    res.mech_theta_deg = np.degrees(mech_ang_rad)
    plot_phi = phi_e[::step] - math.radians(effective_shift_deg)
    plot_cos = np.cos(plot_phi)
    plot_sin = np.sin(plot_phi)
    hd_inst = h_alpha[::step] * plot_cos + h_beta_pos[::step] * plot_sin
    hq_inst = h_alpha[::step] * plot_sin - h_beta_pos[::step] * plot_cos
    res.hd_trace = hd_inst
    res.hq_trace = hq_inst

    # 6.6 自动物理根因诊断提示
    hints = res.root_cause_hints
    if abs(delta_elec_deg) > recipe.pass_tolerance_deg:
        hints.append(
            f"磁钢整体相位偏差 {delta_elec_deg:+.2f}°（需转轴机械分度 {delta_net_mech_deg:+.2f}°）"
        )
    max_duty_dev = max(abs(d - 50.0) for d in duties_pct)
    if max_duty_dev > 1.5:
        hints.append(
            f"霍尔占空比偏离 50% 最大达 {max_duty_dev:.2f}%（磁钢 N/S 充磁不对称或轴向距离偏心，Clarke-Park 已自动免疫该偏差）"
        )
    max_sym_dev = max(abs(s - 120.0) for s in (ab_deg, bc_deg, ca_deg))
    if max_sym_dev > 1.0:
        hints.append(f"三相霍尔互差角最大偏离 120° 达 {max_sym_dev:.2f}°（建议检查霍尔 PCB 贴片位置公差）")
    if len(per_pole) >= 2 and (max(per_pole) - min(per_pole)) > 0.8:
        hints.append(
            f"多对极间角度极差达 {max(per_pole) - min(per_pole):.2f}°（充磁夹具存在单极充磁不均）"
        )
    if not hints:
        hints.append("各项电磁与霍尔对称度指标优良，磁钢位置处于最佳平衡公差带内。")

    return res
