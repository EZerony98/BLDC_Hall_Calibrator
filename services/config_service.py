# -*- coding: utf-8 -*-
"""系统全局设置与多机型 JSON 配方管理器"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Dict, List, Optional

from models.calibration import MotorRecipe

ENGINEER_PASSWORD_KEY = "BLDC_ENGINEER_PASSWORD"
MAX_AUTO_TEST_TIMEOUT_S = 2**31 - 1


class ConfigAndRecipeManager:
    def __init__(self, base_dir: Path):
        self.base_dir = base_dir
        self.config_dir = base_dir / "config"
        self.recipes_dir = self.config_dir / "recipes"

        self.config_dir.mkdir(parents=True, exist_ok=True)
        self.recipes_dir.mkdir(parents=True, exist_ok=True)

        self.settings: dict = self._load_settings()
        self.recipes: Dict[str, MotorRecipe] = {}
        self.reload_recipes()

    def _load_settings(self) -> dict:
        app = self._read_config("app")
        devices = self._read_config("devices")
        plc = devices.get("omron_plc", {})
        if plc.get("enabled", False):
            plc = {**plc, **self._read_config("process")}
        return {**app, "labjack": devices["labjack"], "omron_plc": plc}

    @property
    def auto_test_timeout_s(self) -> int:
        seconds = self.settings["omron_plc"].get("auto_test_timeout_s", 0)
        return seconds if type(seconds) is int and 0 <= seconds <= MAX_AUTO_TEST_TIMEOUT_S else 0

    def save_auto_test_timeout(self, seconds: int) -> None:
        if type(seconds) is not int or not 0 <= seconds <= MAX_AUTO_TEST_TIMEOUT_S:
            raise ValueError("测试时限须以非负整数秒设置")
        path = self.config_dir / "process.json"
        process = self._read_config("process")
        process["auto_test_timeout_s"] = seconds
        with TemporaryDirectory(dir=self.config_dir) as folder:
            staged = Path(folder) / path.name
            staged.write_text(json.dumps(process, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            staged.replace(path)
        self.settings["omron_plc"]["auto_test_timeout_s"] = seconds

    @staticmethod
    def engineer_password_file() -> Path:
        if sys.platform == "win32":
            config_root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        elif sys.platform == "darwin":
            config_root = Path.home() / "Library" / "Application Support"
        else:
            config_root = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
        return config_root / "BLDC_Hall_Calibrator" / ".env"

    def engineer_password(self) -> str:
        password = self._read_engineer_password(self.engineer_password_file())
        if password:
            return password
        if ENGINEER_PASSWORD_KEY in os.environ:
            return os.environ[ENGINEER_PASSWORD_KEY]
        return self._read_engineer_password(self.base_dir / ".env")

    @staticmethod
    def _read_engineer_password(env_path: Path) -> str:
        if env_path.is_file():
            for line in env_path.read_text(encoding="utf-8-sig").splitlines():
                key, separator, value = line.partition("=")
                if separator and key.strip() == ENGINEER_PASSWORD_KEY:
                    value = value.strip()
                    if value.startswith('"'):
                        try:
                            return str(json.loads(value))
                        except ValueError:
                            return ""
                    if value.startswith("'") and value.endswith("'"):
                        return value[1:-1]
                    return value
        return ""

    def _read_config(self, name: str) -> dict:
        path = self.config_dir / f"{name}.json"
        with path.open(encoding="utf-8") as config_file:
            document = json.load(config_file)
        if not isinstance(document, dict):
            raise ValueError(f"{path.name} 必须是 JSON 对象")
        return document

    def reload_recipes(self) -> Dict[str, MotorRecipe]:
        self.recipes.clear()
        for fp in sorted(self.recipes_dir.glob("*.json")):
            try:
                with open(fp, "r", encoding="utf-8") as f:
                    data = json.load(f)
                rec = MotorRecipe.from_dict(data)
                self.recipes[rec.model_code] = rec
            except Exception as exc:
                print(f"[RecipeManager] 读取配方失败 {fp.name}: {exc}")
        return self.recipes

    def list_model_codes(self) -> List[str]:
        return list(self.recipes.keys())

    def get_recipe(self, model_code: str) -> Optional[MotorRecipe]:
        return self.recipes.get(model_code)

    def save_recipe(self, recipe: MotorRecipe, bump_version: bool = True) -> Path:
        if bump_version:
            try:
                major, minor = recipe.recipe_version.split(".")[:2]
                recipe.recipe_version = f"{major}.{int(minor) + 1}"
            except Exception:
                recipe.recipe_version = "1.1"
        recipe.approved_at = datetime.now().strftime("%Y-%m-%d %H:%M")
        self.recipes[recipe.model_code] = recipe
        out_path = self.recipes_dir / f"{recipe.model_code}.json"
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(recipe.to_dict(), f, ensure_ascii=False, indent=2)
        return out_path

    def match_recipe_by_barcode(self, barcode: str) -> Optional[MotorRecipe]:
        """根据扫码枪扫入的条码前缀自动识别对应机型配方"""
        code_upper = barcode.strip().upper()
        if not code_upper:
            return None
        # 按前缀长度降序匹配，避免短前缀误命中
        candidates = sorted(
            self.recipes.values(),
            key=lambda r: len(r.barcode_prefix or r.model_code),
            reverse=True,
        )
        for r in candidates:
            prefix = (r.barcode_prefix or "").strip().upper()
            if prefix and (code_upper.startswith(prefix) or prefix in code_upper):
                return r
        return None
