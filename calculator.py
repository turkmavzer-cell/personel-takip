from __future__ import annotations

from datetime import date, datetime, time, timedelta

from models import (
    AppSettings,
    DayOverride,
    DayRecord,
    EmployeeRaw,
    PayrollSummary,
)


def parse_hhmm(value: str, fallback: str = "08:00") -> time:
    try:
        return datetime.strptime(value.strip(), "%H:%M").time()
    except Exception:
        return datetime.strptime(fallback, "%H:%M").time()


def compute_employee_payroll(
    emp: EmployeeRaw,
    dates: list[date],
    settings: AppSettings,
    monthly_salary: float = 0.0,
    advance: float = 0.0,
    overrides: dict[str, DayOverride] | None = None,
) -> PayrollSummary:
    """Bir personelin tüm ay için giriş/çıkış kartlarını ve maaş özetini hesaplar."""
    overrides = overrides or {}
    work_start_t = parse_hhmm(settings.work_start, "08:00")
    work_end_t = parse_hhmm(settings.work_end, "17:00")
    overnight_cutoff_t = parse_hhmm(settings.overnight_cutoff, "06:30")

    # Standart günlük çalışma süresi (saat)
    ref_day = dates[0] if dates else date.today()
    std_start_ref = datetime.combine(ref_day, work_start_t)
    std_end_ref = datetime.combine(ref_day, work_end_t)
    if std_end_ref <= std_start_ref:
        std_end_ref += timedelta(days=1)
    standard_daily_hours = max(0.5, (std_end_ref - std_start_ref).total_seconds() / 3600.0)

    # Günlük baz gün sayısı
    total_month_days = len(dates) if dates else 30
    work_days_count = sum(1 for d in dates if d.weekday() not in settings.holidays_weekdays)
    if settings.daily_basis == "month_days":
        basis_days = max(1, total_month_days)
    elif settings.daily_basis == "work_days":
        basis_days = max(1, work_days_count)
    else:
        basis_days = 30

    daily_rate = monthly_salary / basis_days if monthly_salary > 0 else 0.0
    hourly_rate = daily_rate / standard_daily_hours if daily_rate > 0 else 0.0
    effective_penalty_mult = (
        settings.penalty_multiplier if settings.apply_penalty_multiplier else 1.0
    )

    # 1. Tüm ayın parmak izlerini kronolojik sırala ve ardışık hatalı basımları ele
    all_punches: list[tuple[date, datetime]] = []
    for d in dates:
        for t_str in emp.punches_by_date.get(d, []):
            try:
                t_obj = datetime.strptime(t_str, "%H:%M").time()
                all_punches.append((d, datetime.combine(d, t_obj)))
            except ValueError:
                continue
    all_punches.sort(key=lambda x: x[1])

    kept_by_date: dict[date, list[datetime]] = {d: [] for d in dates}
    dropped_by_date: dict[date, list[str]] = {d: [] for d in dates}
    last_kept_dt: datetime | None = None
    dedup_delta = timedelta(minutes=max(0, settings.dedup_minutes))

    for d, dt in all_punches:
        if last_kept_dt is not None and (dt - last_kept_dt) <= dedup_delta:
            dropped_by_date[d].append(dt.strftime("%H:%M"))
        else:
            kept_by_date[d].append(dt)
            last_kept_dt = dt

    # 2. Gece mesaisi (Overnight) eşleştirmesi:
    # Gün d'de tek (tek sayıda) parmak izi varsa ve sonraki gün d+1'de overnight_cutoff öncesi
    # bir parmak izi varsa, o sabahki parmak izi d gününün çıkışı olarak alınır.
    overnight_checkout_for_day: dict[date, datetime] = {}
    for idx, d in enumerate(dates):
        punches_d = kept_by_date[d]
        if len(punches_d) % 2 == 1 and idx + 1 < len(dates):
            d_next = dates[idx + 1]
            punches_next = kept_by_date[d_next]
            if punches_next and punches_next[0].time() <= overnight_cutoff_t:
                overnight_dt = punches_next.pop(0)
                overnight_checkout_for_day[d] = overnight_dt

    # 3. Gün gün kartları oluştur ve hesapla
    day_records: list[DayRecord] = []
    total_worked_minutes = 0
    total_overtime_minutes = 0
    total_late_minutes = 0
    total_early_leave_minutes = 0
    attended_days = 0
    absent_days = 0
    holiday_days = 0
    holiday_work_days = 0
    total_overtime_pay = 0.0
    total_late_early_deduction = 0.0
    total_absent_deduction = 0.0

    # Çıkış unutma ayrımı için eşik: mesai bitişinden 2 saat öncesi
    forget_threshold_dt = datetime.combine(ref_day, work_end_t) - timedelta(hours=2)
    forget_threshold_t = forget_threshold_dt.time()

    for d in dates:
        date_str = d.isoformat()
        ov = overrides.get(date_str, DayOverride())
        is_holiday = d.weekday() in settings.holidays_weekdays
        raw_list = list(emp.punches_by_date.get(d, []))
        dropped_list = list(dropped_by_date.get(d, []))
        day_punches = list(kept_by_date.get(d, []))
        overnight_dt = overnight_checkout_for_day.get(d)

        if overnight_dt is not None:
            day_punches.append(overnight_dt)

        # Hiç parmak izi yoksa
        if not day_punches:
            if is_holiday:
                holiday_days += 1
                day_records.append(
                    DayRecord(
                        day_date=d,
                        status="HOLIDAY",
                        status_label="Resmi Tatil",
                        is_holiday=True,
                        raw_punches=raw_list,
                        dropped_punches=dropped_list,
                        override=ov,
                    )
                )
            else:
                absent_days += 1
                abs_ded = daily_rate if ov.excuse_absent else daily_rate * effective_penalty_mult
                total_absent_deduction += abs_ded
                day_records.append(
                    DayRecord(
                        day_date=d,
                        status="ABSENT",
                        status_label="İzinli (1x)" if ov.excuse_absent else "Gelmedi",
                        is_holiday=False,
                        raw_punches=raw_list,
                        dropped_punches=dropped_list,
                        absent_deduction=abs_ded,
                        override=ov,
                    )
                )
            continue

        # Parmak izi var
        attended_days += 1
        forgot_checkout = False
        forgot_checkin = False
        is_overnight = overnight_dt is not None

        if len(day_punches) == 1:
            single_dt = day_punches[0]
            if single_dt.time() <= forget_threshold_t:
                forgot_checkout = True
                check_in = single_dt
                check_out = datetime.combine(d, work_end_t)
                if check_out <= check_in:
                    check_out = check_in
            else:
                forgot_checkin = True
                check_in = datetime.combine(d, work_start_t)
                check_out = single_dt
                if check_out <= check_in:
                    check_in = check_out
        else:
            check_in = day_punches[0]
            check_out = day_punches[-1]

        worked_minutes = max(0, int((check_out - check_in).total_seconds() // 60))
        total_worked_minutes += worked_minutes

        std_start = datetime.combine(d, work_start_t)
        std_end = datetime.combine(d, work_end_t)
        if std_end <= std_start:
            std_end += timedelta(days=1)

        early_arrival_minutes = max(0, int((std_start - check_in).total_seconds() // 60))

        if is_holiday:
            holiday_days += 1
            holiday_work_days += 1
            overtime_minutes = worked_minutes
            ot_pay = (overtime_minutes / 60.0) * hourly_rate * settings.overtime_multiplier
            total_overtime_minutes += overtime_minutes
            total_overtime_pay += ot_pay

            day_records.append(
                DayRecord(
                    day_date=d,
                    status="HOLIDAY_WORK",
                    status_label="Tatil Mesaisi",
                    is_holiday=True,
                    raw_punches=raw_list,
                    dropped_punches=dropped_list,
                    check_in=check_in,
                    check_out=check_out,
                    is_overnight=is_overnight,
                    forgot_checkout=forgot_checkout,
                    forgot_checkin=forgot_checkin,
                    worked_minutes=worked_minutes,
                    early_arrival_minutes=early_arrival_minutes,
                    overtime_minutes=overtime_minutes,
                    overtime_pay=ot_pay,
                    override=ov,
                )
            )
            continue

        # Normal iş günü
        raw_late = max(0, int((check_in - std_start).total_seconds() // 60))
        late_minutes = 0 if raw_late <= settings.late_grace_minutes else raw_late
        early_leave_minutes = max(0, int((std_end - check_out).total_seconds() // 60))
        overtime_minutes = max(0, int((check_out - std_end).total_seconds() // 60))

        late_ded = (
            0.0
            if (late_minutes == 0 or ov.excuse_late)
            else (late_minutes / 60.0) * hourly_rate * effective_penalty_mult
        )
        early_ded = (
            0.0
            if (early_leave_minutes == 0 or ov.excuse_early_leave)
            else (early_leave_minutes / 60.0) * hourly_rate * effective_penalty_mult
        )
        ot_pay = (overtime_minutes / 60.0) * hourly_rate * settings.overtime_multiplier

        total_late_minutes += late_minutes
        total_early_leave_minutes += early_leave_minutes
        total_overtime_minutes += overtime_minutes
        total_late_early_deduction += late_ded + early_ded
        total_overtime_pay += ot_pay

        if is_overnight:
            status = "OVERNIGHT"
            status_label = "Gece Mesaisi"
        elif forgot_checkout:
            status = "FORGOT_CHECKOUT"
            status_label = "İş çıkışı parmak basmayı unuttu"
        elif forgot_checkin:
            status = "FORGOT_CHECKIN"
            status_label = "İş girişi parmak basmayı unuttu"
        elif late_minutes > 0 or early_leave_minutes > 0:
            status = "LATE_OR_EARLY"
            if late_minutes > 0 and early_leave_minutes > 0:
                status_label = "Geç Gelme + Erken Çıkış"
            elif late_minutes > 0:
                status_label = "Geç Geldi"
            else:
                status_label = "Erken Çıktı"
        else:
            status = "NORMAL"
            status_label = "Normal Çalışma"

        day_records.append(
            DayRecord(
                day_date=d,
                status=status,
                status_label=status_label,
                is_holiday=False,
                raw_punches=raw_list,
                dropped_punches=dropped_list,
                check_in=check_in,
                check_out=check_out,
                is_overnight=is_overnight,
                forgot_checkout=forgot_checkout,
                forgot_checkin=forgot_checkin,
                worked_minutes=worked_minutes,
                early_arrival_minutes=early_arrival_minutes,
                late_minutes=late_minutes,
                early_leave_minutes=early_leave_minutes,
                overtime_minutes=overtime_minutes,
                late_deduction=late_ded,
                early_leave_deduction=early_ded,
                overtime_pay=ot_pay,
                override=ov,
            )
        )

    total_deduction = total_late_early_deduction + total_absent_deduction
    net_salary = monthly_salary + total_overtime_pay - total_deduction - advance
    month_key = dates[0].strftime("%Y-%m") if dates else ""

    return PayrollSummary(
        emp_id=emp.emp_id,
        name=emp.name,
        department=emp.department,
        month_key=month_key,
        monthly_salary=monthly_salary,
        advance=advance,
        basis_days=basis_days,
        standard_daily_hours=standard_daily_hours,
        daily_rate=daily_rate,
        hourly_rate=hourly_rate,
        total_worked_minutes=total_worked_minutes,
        total_overtime_minutes=total_overtime_minutes,
        total_late_minutes=total_late_minutes,
        total_early_leave_minutes=total_early_leave_minutes,
        attended_days=attended_days,
        absent_days=absent_days,
        holiday_days=holiday_days,
        holiday_work_days=holiday_work_days,
        overtime_pay=total_overtime_pay,
        late_early_deduction=total_late_early_deduction,
        absent_deduction=total_absent_deduction,
        total_deduction=total_deduction,
        net_salary=net_salary,
        day_records=day_records,
    )
