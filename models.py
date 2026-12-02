from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Optional


@dataclass
class AppSettings:
    """Uygulama genel ayarları."""

    work_start: str = "08:00"
    work_end: str = "17:00"
    overtime_multiplier: float = 2.0
    apply_penalty_multiplier: bool = True
    penalty_multiplier: float = 1.5
    holidays_weekdays: list[int] = field(default_factory=lambda: [4])  # 0=Pzt .. 6=Paz (4=Cuma)
    dedup_minutes: int = 5
    overnight_cutoff: str = "06:30"
    late_grace_minutes: int = 0
    currency: str = "EGP"
    daily_basis: str = "fixed_30"  # fixed_30 | month_days | work_days


@dataclass
class EmployeeRaw:
    """Excel'den okunan ham personel giriş/çıkış kayıtları."""

    emp_id: str
    name: str
    department: str
    punches_by_date: dict[date, list[str]] = field(default_factory=dict)


@dataclass
class ParsedReport:
    """Excel dosyasından ayrıştırılan aylık rapor."""

    file_path: str
    start_date: date
    end_date: date
    dates: list[date]
    employees: list[EmployeeRaw]

    @property
    def month_key(self) -> str:
        return self.start_date.strftime("%Y-%m")


@dataclass
class DayOverride:
    """Gün bazlı kullanıcı müdahalesi (izinli / kesinti kaldırma)."""

    excuse_late: bool = False
    excuse_early_leave: bool = False
    excuse_absent: bool = False

    def has_any_excuse(self) -> bool:
        return self.excuse_late or self.excuse_early_leave or self.excuse_absent


@dataclass
class DayRecord:
    """Bir personelin tek bir güne ait hesaplanmış kart verisi."""

    day_date: date
    status: str  # NORMAL | LATE_OR_EARLY | FORGOT_CHECKOUT | FORGOT_CHECKIN | OVERNIGHT | HOLIDAY | HOLIDAY_WORK | ABSENT
    status_label: str
    is_holiday: bool
    raw_punches: list[str] = field(default_factory=list)
    dropped_punches: list[str] = field(default_factory=list)
    check_in: Optional[datetime] = None
    check_out: Optional[datetime] = None
    is_overnight: bool = False
    forgot_checkout: bool = False
    forgot_checkin: bool = False
    worked_minutes: int = 0
    early_arrival_minutes: int = 0
    late_minutes: int = 0
    early_leave_minutes: int = 0
    overtime_minutes: int = 0
    late_deduction: float = 0.0
    early_leave_deduction: float = 0.0
    absent_deduction: float = 0.0
    overtime_pay: float = 0.0
    override: DayOverride = field(default_factory=DayOverride)

    @property
    def total_deduction(self) -> float:
        return self.late_deduction + self.early_leave_deduction + self.absent_deduction


@dataclass
class PayrollSummary:
    """Bir personelin aylık maaş ve devam özeti."""

    emp_id: str
    name: str
    department: str
    month_key: str
    monthly_salary: float
    advance: float
    basis_days: int
    standard_daily_hours: float
    daily_rate: float
    hourly_rate: float
    total_worked_minutes: int
    total_overtime_minutes: int
    total_late_minutes: int
    total_early_leave_minutes: int
    attended_days: int
    absent_days: int
    holiday_days: int
    holiday_work_days: int
    overtime_pay: float
    late_early_deduction: float
    absent_deduction: float
    total_deduction: float
    net_salary: float
    day_records: list[DayRecord] = field(default_factory=list)
