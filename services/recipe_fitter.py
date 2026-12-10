# -*- coding: utf-8 -*-
"""
后道综合测试工位 CW/CCW 空载电流表导入与最佳单向目标角线性回归定标器
原生支持:
  - 旧版 Excel 97-2003 二进制格式 (.xls BIFF8，如 16MP2-24V.xls、10MP2-24V.xls)
  - 新版 Excel (.xlsx)
  - CSV 报表 (.csv)
"""

import csv
from dataclasses import dataclass
import math
from pathlib import Path
import struct
from typing import Dict, List, Optional, Tuple
import numpy as np


@dataclass
class CurrentSampleRow:
    motor_id: str
    angle_deg: float
    iccw_a: float
    icw_a: float
    nccw_rpm: float = 0.0
    ncw_rpm: float = 0.0
    note: str = ""

    @property
    def diff_ma(self) -> float:
        return (self.icw_a - self.iccw_a) * 1000.0


@dataclass
class RegressionFitResult:
    rows: List[CurrentSampleRow]
    slope_ma_per_deg: float
    intercept_ma: float
    optimal_target_deg: float
    corr_r: float
    r_squared: float
    raw_abs_diff_mean_ma: float
    predicted_abs_diff_mean_ma: float


def _decode_rk(rk: int) -> float:
    is_mult = (rk & 0x01) != 0
    is_int = (rk & 0x02) != 0
    if is_int:
        signed_rk = rk if rk < 0x80000000 else rk - 0x100000000
        val = float(signed_rk >> 2)
    else:
        u64 = (rk & 0xFFFFFFFC) << 32
        val = struct.unpack("<d", struct.pack("<Q", u64))[0]
    if is_mult:
        val /= 100.0
    return val


def _parse_biff8_xls(path: Path) -> List[List[object]]:
    """纯 Python 解析 Excel BIFF8 .xls 文件首个工作表，零外部 COM 依赖"""
    b = path.read_bytes()
    bof_pos = -1
    for i in range(0, len(b) - 8, 2):
        rec_id, rec_len, ver, dt = struct.unpack_from("<HHHH", b, i)
        if rec_id == 0x0809 and ver == 0x0600 and dt == 0x0005 and rec_len in (8, 16):
            bof_pos = i
            break
    if bof_pos < 0:
        raise ValueError(f"无法识别的 .xls 文件头: {path.name}")

    p = bof_pos
    sst: List[str] = []
    sheet_idx = 0
    grid: Dict[Tuple[int, int], object] = {}

    while p < len(b) - 4:
        rec_id, ln = struct.unpack_from("<HH", b, p)
        if rec_id == 0 and ln == 0:
            break
        if p + 4 + ln > len(b):
            break
        d = p + 4
        if rec_id == 0x0809:
            dt = struct.unpack_from("<H", b, d + 2)[0]
            if dt == 0x0010:
                sheet_idx += 1
        elif rec_id == 0x00FC:  # SST
            unique = struct.unpack_from("<I", b, d + 4)[0]
            sp = d + 8
            end = d + ln
            for _ in range(unique):
                if sp + 3 > end:
                    break
                cch = struct.unpack_from("<H", b, sp)[0]
                grbit = b[sp + 2]
                sp += 3
                rich = 0
                ext = 0
                if grbit & 0x08:
                    rich = struct.unpack_from("<H", b, sp)[0]
                    sp += 2
                if grbit & 0x04:
                    ext = struct.unpack_from("<i", b, sp)[0]
                    sp += 4
                if grbit & 0x01:
                    s = b[sp : sp + cch * 2].decode("utf-16le", errors="replace")
                    sp += cch * 2
                else:
                    s = b[sp : sp + cch].decode("latin1", errors="replace")
                    sp += cch
                sp += rich * 4 + ext
                sst.append(s)
        elif sheet_idx == 1:
            if rec_id == 0x00FD:  # LABELSST
                r, c, _, idx = struct.unpack_from("<HHHI", b, d)
                if 0 <= idx < len(sst):
                    grid[(r, c)] = sst[idx]
            elif rec_id in (0x0203, 0x0006):  # NUMBER or FORMULA
                r, c = struct.unpack_from("<HH", b, d)
                val = struct.unpack_from("<d", b, d + 6)[0]
                grid[(r, c)] = val
            elif rec_id == 0x027E:  # RK
                r, c, _ = struct.unpack_from("<HHH", b, d)
                rk = struct.unpack_from("<I", b, d + 6)[0]
                grid[(r, c)] = _decode_rk(rk)
            elif rec_id == 0x00BD:  # MULRK
                r, fc = struct.unpack_from("<HH", b, d)
                lc = struct.unpack_from("<H", b, d + ln - 2)[0]
                off = d + 4
                for col in range(fc, lc + 1):
                    rk = struct.unpack_from("<I", b, off + 2)[0]
                    grid[(r, col)] = _decode_rk(rk)
                    off += 6
        p += 4 + ln

    if not grid:
        return []
    max_r = max(k[0] for k in grid)
    max_c = max(k[1] for k in grid)
    rows_out: List[List[object]] = []
    for r in range(max_r + 1):
        row = [grid.get((r, c), "") for c in range(max_c + 1)]
        if any(str(x).strip() != "" for x in row):
            rows_out.append(row)
    return rows_out


def load_current_test_file(
    path: Path, db_angle_lookup: Optional[Dict[str, float]] = None
) -> List[CurrentSampleRow]:
    """
    读取 .xls / .xlsx / .csv 测试表，若提供 db_angle_lookup (条码->本机Clarke-Park相量角)，
    优先使用本机实测相量角进行关联回归；否则使用表格内的角度列。
    """
    suffix = path.suffix.lower()
    raw_rows: List[List[object]] = []
    if suffix == ".xls":
        raw_rows = _parse_biff8_xls(path)
    elif suffix == ".xlsx":
        import openpyxl

        wb = openpyxl.load_workbook(path, data_only=True)
        ws = wb.active
        for row in ws.iter_rows(values_only=True):
            if row and any(v is not None and str(v).strip() != "" for v in row):
                raw_rows.append(["" if v is None else v for v in row])
    elif suffix == ".csv":
        with open(path, "r", encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                if any(c.strip() for c in row):
                    raw_rows.append(row)
    else:
        raise ValueError(f"不支持的文件格式: {suffix}")

    # 自动识别表头行
    header_idx = -1
    col_map: Dict[str, int] = {}
    for r_i, row in enumerate(raw_rows[:6]):
        texts = [str(x).strip().lower() for x in row]
        joined = " ".join(texts)
        if "ccw" in joined and "cw" in joined:
            header_idx = r_i
            for c_i, t in enumerate(texts):
                if any(k in t for k in ("序号", "编号", "条码", "sn", "id")):
                    col_map.setdefault("id", c_i)
                elif ("角" in t or "angle" in t or "park" in t) and "δ" not in t and "da" not in t:
                    col_map.setdefault("ang", c_i)
                elif "ccw" in t and ("流" in t or "curr" in t or "(a)" in t):
                    col_map.setdefault("iccw", c_i)
                elif "cw" in t and "ccw" not in t and ("流" in t or "curr" in t or "(a)" in t):
                    col_map.setdefault("icw", c_i)
                elif "ccw" in t and ("速" in t or "rpm" in t):
                    col_map.setdefault("nccw", c_i)
                elif "cw" in t and "ccw" not in t and ("速" in t or "rpm" in t):
                    col_map.setdefault("ncw", c_i)
                elif "备" in t or "note" in t:
                    col_map.setdefault("note", c_i)
            break

    if header_idx < 0 or "iccw" not in col_map or "icw" not in col_map:
        raise ValueError("未能在文件中找到 'ccw电流' 和 'cw电流' 表头列。")

    samples: List[CurrentSampleRow] = []
    for row in raw_rows[header_idx + 1 :]:
        try:
            m_id = str(row[col_map.get("id", 0)]).strip()
            if not m_id:
                continue
            iccw = float(row[col_map["iccw"]])
            icw = float(row[col_map["icw"]])

            if db_angle_lookup and m_id in db_angle_lookup:
                ang = float(db_angle_lookup[m_id])
            elif "ang" in col_map and str(row[col_map["ang"]]).strip() != "":
                ang = float(row[col_map["ang"]])
            else:
                continue

            nccw = float(row[col_map["nccw"]]) if "nccw" in col_map and str(row[col_map["nccw"]]).strip() else 0.0
            ncw = float(row[col_map["ncw"]]) if "ncw" in col_map and str(row[col_map["ncw"]]).strip() else 0.0
            note = str(row[col_map["note"]]).strip() if "note" in col_map and col_map["note"] < len(row) else ""
            samples.append(
                CurrentSampleRow(
                    motor_id=m_id,
                    angle_deg=ang,
                    iccw_a=iccw,
                    icw_a=icw,
                    nccw_rpm=nccw,
                    ncw_rpm=ncw,
                    note=note,
                )
            )
        except (ValueError, IndexError):
            continue

    if len(samples) < 2:
        raise ValueError("有效电机电流样本不足 2 条，无法执行线性回归拟合。")
    return samples


def fit_optimal_target_angle(samples: List[CurrentSampleRow]) -> RegressionFitResult:
    """对 ΔI(mA) = I_CW - I_CCW 与角度做最小二乘线性回归，求解 ΔI = 0 的最优单向目标角"""
    xs = np.array([s.angle_deg for s in samples], dtype=float)
    ys = np.array([s.diff_ma for s in samples], dtype=float)

    mx = float(np.mean(xs))
    my = float(np.mean(ys))
    dx = xs - mx
    dy = ys - my

    sxx = float(np.sum(dx * dx))
    syy = float(np.sum(dy * dy))
    sxy = float(np.sum(dx * dy))

    if sxx < 1e-9:
        raise ValueError("所有样本的角度完全相同，无法拟合斜率。")

    slope = sxy / sxx
    intercept = my - slope * mx
    corr_r = sxy / math.sqrt(max(sxx * syy, 1e-12))

    if abs(slope) > 1e-6:
        opt_deg = -intercept / slope
    else:
        opt_deg = mx

    raw_abs = float(np.mean(np.abs(ys)))
    residuals = ys - (slope * xs + intercept)
    pred_abs = float(np.mean(np.abs(residuals)))

    return RegressionFitResult(
        rows=samples,
        slope_ma_per_deg=slope,
        intercept_ma=intercept,
        optimal_target_deg=opt_deg,
        corr_r=corr_r,
        r_squared=corr_r * corr_r,
        raw_abs_diff_mean_ma=raw_abs,
        predicted_abs_diff_mean_ma=pred_abs,
    )
