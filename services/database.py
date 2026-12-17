# -*- coding: utf-8 -*-
"""SQLite 生产过站记录、夹爪分度迭代明细与 SPC 统计查询模块"""

import contextlib
import csv
from datetime import datetime
from pathlib import Path
import sqlite3
from typing import Dict, List, Optional, Tuple

from models.calibration import DspResult, IterationStep, MotorRecipe


class CalibrationDatabase:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextlib.contextmanager
    def _session(self):
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._session() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS production_records (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    motor_barcode TEXT NOT NULL,
                    model_code TEXT NOT NULL,
                    recipe_version TEXT,
                    init_park_deg REAL,
                    final_park_deg REAL,
                    target_deg REAL,
                    residual_delta_deg REAL,
                    iter_count INTEGER,
                    duty_a REAL,
                    duty_b REAL,
                    duty_c REAL,
                    inter_ab REAL,
                    inter_bc REAL,
                    inter_ca REAL,
                    rpm_mech REAL,
                    result_status TEXT NOT NULL,
                    ng_reason TEXT,
                    waveform_path TEXT,
                    created_at TEXT NOT NULL,
                    source_kind TEXT NOT NULL DEFAULT 'legacy'
                );

                CREATE INDEX IF NOT EXISTS idx_prod_barcode ON production_records(motor_barcode);
                CREATE INDEX IF NOT EXISTS idx_prod_model ON production_records(model_code);

                CREATE TABLE IF NOT EXISTS adjust_iterations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    record_id INTEGER,
                    motor_barcode TEXT,
                    model_code TEXT,
                    iter_no INTEGER,
                    measured_park_deg REAL,
                    delta_elec_deg REAL,
                    cmd_mech_deg REAL,
                    actual_moved_mech_deg REAL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_role TEXT,
                    action_type TEXT,
                    target_model TEXT,
                    detail TEXT,
                    created_at TEXT NOT NULL
                );
                """
            )
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(production_records)")}
            if "source_kind" not in columns:
                conn.execute(
                    "ALTER TABLE production_records ADD COLUMN source_kind TEXT NOT NULL DEFAULT 'legacy'"
                )

    def barcode_exists(self, barcode: str) -> bool:
        with self._session() as conn:
            cur = conn.execute(
                "SELECT 1 FROM production_records "
                "WHERE motor_barcode = ? AND result_status = 'PASS' AND source_kind != 'legacy' LIMIT 1",
                (barcode.strip(),),
            )
            return cur.fetchone() is not None

    def save_production_run(
        self,
        barcode: str,
        recipe: MotorRecipe,
        init_park_deg: Optional[float],
        final_res: Optional[DspResult],
        iterations: List[IterationStep],
        result_status: str,
        ng_reason: str = "",
        waveform_path: str = "",
        source_kind: str = "PLC",
        iteration_count: Optional[int] = None,
    ) -> int:
        now_str = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        has_angle = final_res is not None and final_res.angle_valid
        duty = tuple(round(value, 2) for value in final_res.duty_cycles_pct) if final_res else (None,) * 3
        spacing = tuple(round(value, 2) for value in final_res.inter_phase_deg) if final_res else (None,) * 3
        with self._session() as conn:
            cur = conn.execute(
                """
                INSERT INTO production_records (
                    motor_barcode, model_code, recipe_version,
                    init_park_deg, final_park_deg, target_deg, residual_delta_deg,
                    iter_count, duty_a, duty_b, duty_c, inter_ab, inter_bc, inter_ca,
                    rpm_mech, result_status, ng_reason, waveform_path, created_at, source_kind
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    barcode.strip(),
                    recipe.model_code,
                    recipe.recipe_version,
                    round(init_park_deg, 4) if init_park_deg is not None else None,
                    round(final_res.park_angle_deg, 4) if has_angle else None,
                    round(recipe.target_angle_deg, 4),
                    round(final_res.delta_elec_deg, 4) if has_angle else None,
                    max(0, len(iterations) - 1) if iteration_count is None else iteration_count,
                    *duty,
                    *spacing,
                    round(final_res.rpm_mech, 1) if final_res else None,
                    result_status,
                    ng_reason,
                    waveform_path,
                    now_str,
                    source_kind,
                ),
            )
            rec_id = int(cur.lastrowid)
            for step in iterations:
                conn.execute(
                    """
                    INSERT INTO adjust_iterations (
                        record_id, motor_barcode, model_code, iter_no,
                        measured_park_deg, delta_elec_deg, cmd_mech_deg,
                        actual_moved_mech_deg, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rec_id,
                        barcode.strip(),
                        recipe.model_code,
                        step.iter_no,
                        round(step.measured_park_deg, 4),
                        round(step.delta_elec_deg, 4),
                        round(step.cmd_mech_deg, 4),
                        round(step.actual_moved_mech_deg, 4),
                        now_str,
                    ),
                )
            return rec_id

    def fetch_recent_records(
        self, limit: int = 50, model_code: Optional[str] = None, real_only: bool = False
    ) -> List[dict]:
        terms, arguments = [], []
        if model_code:
            terms.append("model_code = ?")
            arguments.append(model_code)
        if real_only:
            terms.append("source_kind != 'legacy'")
        where = f" WHERE {' AND '.join(terms)}" if terms else ""
        with self._session() as conn:
            cur = conn.execute(
                f"SELECT * FROM production_records{where} ORDER BY id DESC LIMIT ?",
                (*arguments, limit),
            )
            return [dict(r) for r in cur.fetchall()]

    def fetch_shift_summary(self) -> Tuple[int, int, float]:
        today_prefix = datetime.now().strftime("%Y-%m-%d") + "%"
        with self._session() as conn:
            total = conn.execute(
                "SELECT COUNT(*) FROM production_records WHERE created_at LIKE ? AND source_kind != 'legacy'",
                (today_prefix,),
            ).fetchone()[0]
            passed = conn.execute(
                "SELECT COUNT(*) FROM production_records "
                "WHERE created_at LIKE ? AND result_status = 'PASS' AND source_kind != 'legacy'",
                (today_prefix,),
            ).fetchone()[0]
            avg_iter_row = conn.execute(
                "SELECT AVG(iter_count) FROM production_records "
                "WHERE created_at LIKE ? AND result_status = 'PASS' AND source_kind != 'legacy'",
                (today_prefix,),
            ).fetchone()[0]
            avg_iter = float(avg_iter_row) if avg_iter_row is not None else 0.0
            return int(total), int(passed), avg_iter

    def fetch_springback_pairs(self, model_code: Optional[str] = None) -> List[Tuple[float, float]]:
        """提取历史指令机械角与实测机械滑移角散点对 (用于研发 Tab 3 回弹曲线分析)"""
        sql = (
            "SELECT i.cmd_mech_deg, i.actual_moved_mech_deg FROM adjust_iterations i "
            "JOIN production_records p ON p.id = i.record_id WHERE p.source_kind = 'PLC' "
            "AND ABS(i.cmd_mech_deg) > 0.02 AND ABS(i.actual_moved_mech_deg) > 0.001"
        )
        with self._session() as conn:
            if model_code:
                cur = conn.execute(sql + " AND i.model_code = ?", (model_code,))
            else:
                cur = conn.execute(sql)
            return [(float(r[0]), float(r[1])) for r in cur.fetchall()]

    def build_barcode_angle_lookup(self) -> Dict[str, float]:
        """返回 {条码及末尾4位序号: 终测相量角} 供跨工位电流导入自动匹配"""
        lookup: Dict[str, float] = {}
        with self._session() as conn:
            cur = conn.execute(
                "SELECT motor_barcode, final_park_deg FROM production_records "
                "WHERE source_kind != 'legacy' AND final_park_deg IS NOT NULL ORDER BY id"
            )
            for barcode, ang in cur.fetchall():
                bc = str(barcode).strip()
                lookup[bc] = float(ang)
                if len(bc) >= 4:
                    lookup[bc[-4:]] = float(ang)
        return lookup

    def export_records_csv(
        self, out_path: Path, model_code: Optional[str] = None, shift_only: bool = False
    ) -> int:
        rows = self.fetch_recent_records(limit=5000, model_code=model_code, real_only=shift_only)
        if shift_only:
            today = datetime.now().strftime("%Y-%m-%d")
            rows = [row for row in rows if row["created_at"].startswith(today)]
        with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.writer(f)
            writer.writerow(
                [
                    "记录ID",
                    "电机条码",
                    "机型",
                    "初测相量角(°)",
                    "终测相量角(°)",
                    "目标角(°)",
                    "残余偏差Δθ(°)",
                    "调角次数",
                    "占空比A(%)",
                    "占空比B(%)",
                    "占空比C(%)",
                    "反拖转速(RPM)",
                    "判定结果",
                    "NG原因",
                    "标定时间",
                    "数据来源",
                ]
            )
            for r in rows:
                writer.writerow(
                    [
                        r["id"],
                        r["motor_barcode"],
                        r["model_code"],
                        r["init_park_deg"],
                        r["final_park_deg"],
                        r["target_deg"],
                        r["residual_delta_deg"],
                        r["iter_count"],
                        r["duty_a"],
                        r["duty_b"],
                        r["duty_c"],
                        r["rpm_mech"],
                        r["result_status"],
                        r["ng_reason"],
                        r["created_at"],
                        {"T7": "手动实测", "PLC": "PLC 闭环"}.get(r["source_kind"], "历史来源待确认"),
                    ]
                )
        return len(rows)

    def log_audit(self, user_role: str, action_type: str, target_model: str, detail: str) -> None:
        with self._session() as conn:
            conn.execute(
                "INSERT INTO audit_logs (user_role, action_type, target_model, detail, created_at) VALUES (?, ?, ?, ?, ?)",
                (user_role, action_type, target_model, detail, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )
