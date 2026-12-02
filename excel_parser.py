from __future__ import annotations

import os
import re
from datetime import date, datetime, timedelta
from typing import Any

from models import EmployeeRaw, ParsedReport

DATE_RANGE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})\s*[~-]\s*(\d{4}-\d{2}-\d{2})")
TIME_TOKEN_RE = re.compile(r"\b\d{2}:\d{2}\b|\d{2}:\d{2}")


def _read_sheet_rows(file_path: str) -> tuple[str, list[list[Any]]]:
    """Excel (.xls veya .xlsx) dosyasından Att.log report sayfasının satırlarını okur."""
    ext = os.path.splitext(file_path)[1].lower()
    if ext == ".xls":
        import xlrd

        wb = xlrd.open_workbook(file_path)
        sheet_names = wb.sheet_names()
        target_name = _pick_target_sheet(sheet_names, lambda n: _sheet_preview_xls(wb.sheet_by_name(n)))
        sh = wb.sheet_by_name(target_name)
        rows = [[sh.cell_value(r, c) for c in range(sh.ncols)] for r in range(sh.nrows)]
        return target_name, rows

    if ext in (".xlsx", ".xlsm"):
        import openpyxl

        wb = openpyxl.load_workbook(file_path, data_only=True, read_only=True)
        try:
            sheet_names = wb.sheetnames
            target_name = _pick_target_sheet(sheet_names, lambda n: _sheet_preview_xlsx(wb[n]))
            ws = wb[target_name]
            rows = [list(row) for row in ws.iter_rows(values_only=True)]
            return target_name, rows
        finally:
            wb.close()

    raise ValueError(f"Desteklenmeyen dosya uzantısı: {ext}")


def _sheet_preview_xls(sh: Any) -> str:
    parts: list[str] = []
    for r in range(min(10, sh.nrows)):
        for c in range(min(15, sh.ncols)):
            v = sh.cell_value(r, c)
            if v not in (None, ""):
                parts.append(str(v))
    return " ".join(parts)


def _sheet_preview_xlsx(ws: Any) -> str:
    parts: list[str] = []
    for r_idx, row in enumerate(ws.iter_rows(values_only=True)):
        if r_idx >= 10:
            break
        for v in row[:15]:
            if v not in (None, ""):
                parts.append(str(v))
    return " ".join(parts)


def _pick_target_sheet(sheet_names: list[str], preview_fn: Any) -> str:
    for name in sheet_names:
        if "att.log" in name.lower() or "att log" in name.lower():
            return name
    for name in sheet_names:
        txt = preview_fn(name).lower()
        if "attendance record report" in txt or ("id:" in txt and "name:" in txt):
            return name
    return sheet_names[0]


def _cell_str(val: Any) -> str:
    if val is None:
        return ""
    if isinstance(val, float) and val.is_integer():
        return str(int(val))
    return str(val).strip()


def _extract_date_range(rows: list[list[Any]]) -> tuple[date, date]:
    for row in rows[:10]:
        for cell in row:
            s = _cell_str(cell)
            m = DATE_RANGE_RE.search(s)
            if m:
                start_d = datetime.strptime(m.group(1), "%Y-%m-%d").date()
                end_d = datetime.strptime(m.group(2), "%Y-%m-%d").date()
                return start_d, end_d
    raise ValueError("Excel dosyasında tarih aralığı (YYYY-MM-DD ~ YYYY-MM-DD) bulunamadı.")


def _find_day_columns(rows: list[list[Any]], start_date: date, end_date: date) -> tuple[int, dict[int, date]]:
    """Gün numaralarının (1..31) bulunduğu satırı ve sütun -> date eşlemesini döndürür."""
    total_days = (end_date - start_date).days + 1
    date_by_day_num: dict[int, date] = {}
    for offset in range(total_days):
        d = start_date + timedelta(days=offset)
        date_by_day_num[d.day] = d

    for r_idx, row in enumerate(rows[:12]):
        col_map: dict[int, date] = {}
        for c_idx, cell in enumerate(row):
            s = _cell_str(cell)
            if s.isdigit():
                day_num = int(s)
                if day_num in date_by_day_num:
                    col_map[c_idx] = date_by_day_num[day_num]
        if len(col_map) >= min(15, total_days):
            return r_idx, col_map

    raise ValueError("Excel dosyasında gün numaraları satırı (1..30/31) bulunamadı.")


def _extract_header_value(row: list[Any], label_prefix: str) -> str:
    """'ID:', 'Name:', 'Dept.:' etiketinin sağındaki ilk boş olmayan hücreyi döndürür."""
    target = label_prefix.lower()
    for idx, cell in enumerate(row):
        s = _cell_str(cell).lower()
        if s == target or s.startswith(target):
            for j in range(idx + 1, min(idx + 6, len(row))):
                val = _cell_str(row[j])
                if val:
                    return val
    return ""


def parse_attendance_excel(file_path: str) -> ParsedReport:
    """ZKTeco / StandardReport Excel dosyasını ayrıştırıp ParsedReport döndürür."""
    if not os.path.exists(file_path):
        raise FileNotFoundError(f"Excel dosyası bulunamadı: {file_path}")

    _, rows = _read_sheet_rows(file_path)
    start_date, end_date = _extract_date_range(rows)
    day_row_idx, col_to_date = _find_day_columns(rows, start_date, end_date)

    total_days = (end_date - start_date).days + 1
    all_dates = [start_date + timedelta(days=i) for i in range(total_days)]

    employees: list[EmployeeRaw] = []
    r = day_row_idx + 1
    while r < len(rows):
        row = rows[r]
        row_text = " ".join(_cell_str(c) for c in row[:12]).lower()
        if "id:" in row_text and "name:" in row_text:
            emp_id = _extract_header_value(row, "ID:")
            name = _extract_header_value(row, "Name:")
            dept = _extract_header_value(row, "Dept.:") or _extract_header_value(row, "Department:")

            punch_row = rows[r + 1] if r + 1 < len(rows) else []
            punches_by_date: dict[date, list[str]] = {d: [] for d in all_dates}

            for c_idx, d in col_to_date.items():
                if c_idx < len(punch_row):
                    cell_txt = _cell_str(punch_row[c_idx])
                    if cell_txt:
                        tokens = re.findall(r"\d{2}:\d{2}", cell_txt)
                        punches_by_date[d] = tokens

            employees.append(
                EmployeeRaw(
                    emp_id=emp_id or str(len(employees) + 1),
                    name=name or f"Personel {emp_id}",
                    department=dept,
                    punches_by_date=punches_by_date,
                )
            )
            r += 2
        else:
            r += 1

    if not employees:
        raise ValueError("Excel dosyasında personel kaydı bulunamadı.")

    return ParsedReport(
        file_path=file_path,
        start_date=start_date,
        end_date=end_date,
        dates=all_dates,
        employees=employees,
    )
