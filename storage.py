from __future__ import annotations

import json
import os
from dataclasses import asdict
from typing import Any

from models import AppSettings, DayOverride


class AppStorage:
    """Ayarları, maaşları, avansları ve günlük izinleri JSON dosyasında saklar."""

    def __init__(self, base_dir: str) -> None:
        self.data_dir = os.path.join(base_dir, "data")
        os.makedirs(self.data_dir, exist_ok=True)
        self.file_path = os.path.join(self.data_dir, "app_data.json")
        self._data: dict[str, Any] = {
            "last_excel_path": "",
            "settings": asdict(AppSettings()),
            "salaries": {},
            "advances": {},
            "overrides": {},
        }
        self.load()

    def load(self) -> None:
        if not os.path.exists(self.file_path):
            return
        try:
            with open(self.file_path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw, dict):
                self._data.update(raw)
        except Exception:
            pass

    def save(self) -> None:
        os.makedirs(self.data_dir, exist_ok=True)
        with open(self.file_path, "w", encoding="utf-8") as f:
            json.dump(self._data, f, ensure_ascii=False, indent=2)

    def get_last_excel_path(self) -> str:
        return str(self._data.get("last_excel_path", ""))

    def set_last_excel_path(self, path: str) -> None:
        self._data["last_excel_path"] = path
        self.save()

    def get_settings(self) -> AppSettings:
        raw = self._data.get("settings", {})
        defaults = asdict(AppSettings())
        merged = {**defaults, **(raw if isinstance(raw, dict) else {})}
        return AppSettings(
            work_start=str(merged["work_start"]),
            work_end=str(merged["work_end"]),
            overtime_multiplier=float(merged["overtime_multiplier"]),
            apply_penalty_multiplier=bool(merged["apply_penalty_multiplier"]),
            penalty_multiplier=float(merged["penalty_multiplier"]),
            holidays_weekdays=[int(x) for x in merged["holidays_weekdays"]],
            dedup_minutes=int(merged["dedup_minutes"]),
            overnight_cutoff=str(merged["overnight_cutoff"]),
            late_grace_minutes=int(merged["late_grace_minutes"]),
            currency=str(merged["currency"]),
            daily_basis=str(merged["daily_basis"]),
        )

    def set_settings(self, settings: AppSettings) -> None:
        self._data["settings"] = asdict(settings)
        self.save()

    def get_salary(self, emp_id: str) -> float:
        salaries = self._data.get("salaries", {})
        return float(salaries.get(str(emp_id), 0.0))

    def set_salary(self, emp_id: str, amount: float) -> None:
        salaries = self._data.setdefault("salaries", {})
        salaries[str(emp_id)] = float(amount)
        self.save()

    def get_advance(self, month_key: str, emp_id: str) -> float:
        advances = self._data.get("advances", {})
        month_map = advances.get(month_key, {})
        return float(month_map.get(str(emp_id), 0.0))

    def set_advance(self, month_key: str, emp_id: str, amount: float) -> None:
        advances = self._data.setdefault("advances", {})
        month_map = advances.setdefault(month_key, {})
        month_map[str(emp_id)] = float(amount)
        self.save()

    def get_overrides(self, month_key: str, emp_id: str) -> dict[str, DayOverride]:
        overrides_root = self._data.get("overrides", {})
        emp_map = overrides_root.get(month_key, {}).get(str(emp_id), {})
        result: dict[str, DayOverride] = {}
        for d_str, vals in emp_map.items():
            if isinstance(vals, dict):
                result[d_str] = DayOverride(
                    excuse_late=bool(vals.get("excuse_late", False)),
                    excuse_early_leave=bool(vals.get("excuse_early_leave", False)),
                    excuse_absent=bool(vals.get("excuse_absent", False)),
                )
        return result

    def set_override(
        self, month_key: str, emp_id: str, date_iso: str, ov: DayOverride
    ) -> None:
        overrides_root = self._data.setdefault("overrides", {})
        month_map = overrides_root.setdefault(month_key, {})
        emp_map = month_map.setdefault(str(emp_id), {})
        if ov.has_any_excuse():
            emp_map[date_iso] = asdict(ov)
        else:
            emp_map.pop(date_iso, None)
        self.save()
