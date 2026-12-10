# -*- coding: utf-8 -*-
"""六通道波形的 NPZ 归档及既有 NPZ/CSV 读取。"""

import csv
from datetime import datetime
from pathlib import Path
import re
import tempfile
from typing import Optional
import numpy as np

from models.calibration import BemfAngleReference, WaveformFrame


def _filename_component(value: str) -> str:
    text = re.sub(r"[^\w.-]", "_", value.strip()).strip(".")
    return text.encode("utf-8")[:80].decode("utf-8", errors="ignore")


def waveform_export_filename(frame: WaveformFrame, model_code: str) -> str:
    model = _filename_component(model_code) or "motor"
    serial = _filename_component(frame.serial_number) or "NOSN"
    captured_at = datetime.fromtimestamp(frame.timestamp)
    return f"{model}_{serial}_{captured_at:%Y%m%d_%H%M%S}.npz"


def save_waveform_npz(
    frame: WaveformFrame, base_dir: Path, barcode: str, prefix: str = "NG", *, model_code: str = ""
) -> Path:
    saved_at = datetime.now()
    day_dir = base_dir / "data" / "ng_waveforms" / saved_at.strftime("%Y-%m-%d")
    day_dir.mkdir(parents=True, exist_ok=True)
    serial = _filename_component(barcode) or "NOSN"
    model = _filename_component(model_code)
    name = "_".join(part for part in (prefix, model, serial, saved_at.strftime("%H%M%S")) if part)
    out_path = day_dir / f"{name}.npz"
    write_waveform_npz(frame, out_path, model_code, serial_number=barcode)
    return out_path


def write_waveform_npz(
    frame: WaveformFrame, path: Path, model_code: str = "", serial_number: Optional[str] = None
) -> None:
    arrays = {
        "u_a": frame.u_a, "u_b": frame.u_b, "u_c": frame.u_c,
        "h_a": frame.h_a, "h_b": frame.h_b, "h_c": frame.h_c,
        "sample_rate_hz": [frame.sample_rate_hz],
        "timestamp": [frame.timestamp],
        "dropped_scans": [frame.dropped_scans],
        "source_label": frame.source_label,
        "bemf_angle_reference": frame.bemf_angle_reference.value,
        "model_code": model_code,
        "serial_number": frame.serial_number if serial_number is None else serial_number,
    }
    if frame.hall_voltage_v is not None:
        arrays.update(zip(("hall_a_v", "hall_b_v", "hall_c_v"), frame.hall_voltage_v))

    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="wb", dir=path.parent, delete=False) as temp:
            temporary_path = Path(temp.name)
            np.savez_compressed(temp, **arrays)
        temporary_path.replace(path)
    finally:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)


def load_waveform_file(path: Path) -> WaveformFrame:
    """支持加载 .npz 压缩包或示波器/采集卡导出的 6 列 .csv 原始波形"""
    suffix = path.suffix.lower()
    if suffix == ".npz":
        with np.load(path, allow_pickle=False) as data:
            hall_voltages = ("hall_a_v", "hall_b_v", "hall_c_v")
            serial = str(data["serial_number"].item()) if "serial_number" in data else ""
            if path.name.startswith("RD_MANUAL_") and "model_code" in data and not data["model_code"].item():
                # 旧版研发保存把机型写在了 SN 字段里。
                serial = ""
            reference = BemfAngleReference.INPUT_CHANNELS
            if "bemf_angle_reference" in data:
                reference = BemfAngleReference(data["bemf_angle_reference"].item())
            return WaveformFrame(
                u_a=data["u_a"].astype(float),
                u_b=data["u_b"].astype(float),
                u_c=data["u_c"].astype(float),
                h_a=data["h_a"].astype(float),
                h_b=data["h_b"].astype(float),
                h_c=data["h_c"].astype(float),
                sample_rate_hz=float(data["sample_rate_hz"][0]) if "sample_rate_hz" in data else 20000.0,
                timestamp=float(data["timestamp"][0]) if "timestamp" in data else 0.0,
                source_label=str(data["source_label"]) if "source_label" in data else f"回放: {path.name}",
                dropped_scans=int(data["dropped_scans"][0]) if "dropped_scans" in data else 0,
                hall_voltage_v=tuple(data[key].astype(float) for key in hall_voltages)
                if all(key in data for key in hall_voltages) else None,
                bemf_angle_reference=reference,
                serial_number=serial,
            )
    if suffix == ".csv":
        rows = []
        with open(path, "r", encoding="utf-8-sig") as f:
            for row in csv.reader(f):
                try:
                    vals = [float(x) for x in row if x.strip() != ""]
                    if len(vals) >= 6:
                        rows.append(vals)
                except ValueError:
                    continue
        if len(rows) < 64:
            raise ValueError("CSV 波形有效数据行不足 64 行（需至少包含 Ua,Ub,Uc,Ha,Hb,Hc 六列或 Time+六列）")
        arr = np.array(rows, dtype=float)
        if arr.shape[1] >= 7:
            # 第 0 列为时间轴 t (s)
            dt = float(np.median(np.diff(arr[:, 0])))
            fs = 1.0 / dt if dt > 1e-9 else 20000.0
            cols = arr[:, 1:7]
        else:
            fs = 20000.0
            cols = arr[:, 0:6]
        return WaveformFrame(
            u_a=cols[:, 0],
            u_b=cols[:, 1],
            u_c=cols[:, 2],
            h_a=(cols[:, 3] > 1.5).astype(float) if np.max(cols[:, 3]) > 1.5 else cols[:, 3],
            h_b=(cols[:, 4] > 1.5).astype(float) if np.max(cols[:, 4]) > 1.5 else cols[:, 4],
            h_c=(cols[:, 5] > 1.5).astype(float) if np.max(cols[:, 5]) > 1.5 else cols[:, 5],
            sample_rate_hz=fs,
            source_label=f"CSV回放: {path.name}",
        )
    raise ValueError(f"不支持的波形文件类型: {suffix}")
