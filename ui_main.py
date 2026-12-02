from __future__ import annotations

import os
from functools import partial

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from calculator import compute_employee_payroll
from excel_parser import parse_attendance_excel
from models import AppSettings, DayOverride, DayRecord, ParsedReport, PayrollSummary
from payroll_print import PayrollPrintDialog
from storage import AppStorage
from ui_settings import SettingsDialog

TR_MONTHS = {
    1: "Ocak",
    2: "Şubat",
    3: "Mart",
    4: "Nisan",
    5: "Mayıs",
    6: "Haziran",
    7: "Temmuz",
    8: "Ağustos",
    9: "Eylül",
    10: "Ekim",
    11: "Kasım",
    12: "Aralık",
}

TR_WEEKDAYS = {
    0: "Pazartesi",
    1: "Salı",
    2: "Çarşamba",
    3: "Perşembe",
    4: "Cuma",
    5: "Cumartesi",
    6: "Pazar",
}


def fmt_minutes(mins: int) -> str:
    h, m = divmod(max(0, int(mins)), 60)
    if h > 0 and m > 0:
        return f"{h}s {m}dk"
    if h > 0:
        return f"{h}s"
    return f"{m}dk"


def fmt_money(val: float, currency: str) -> str:
    return f"{val:,.2f} {currency}".replace(",", " ")


def group_records_by_week(
    records: list[DayRecord], holidays_weekdays: list[int]
) -> list[list[DayRecord]]:
    """Gün kayıtlarını ayarlardaki tatil düzenine göre haftalara böler."""
    if not records:
        return []
    # Mısır (sadece Cuma tatil) ise hafta Cumartesi (5) başlar; aksi halde Pazartesi (0)
    week_start_day = 5 if (4 in holidays_weekdays and 5 not in holidays_weekdays) else 0
    weeks: list[list[DayRecord]] = []
    current: list[DayRecord] = []
    for rec in records:
        if current and rec.day_date.weekday() == week_start_day:
            weeks.append(current)
            current = []
        current.append(rec)
    if current:
        weeks.append(current)
    return weeks


class DayCardWidget(QFrame):
    """Tek bir güne ait giriş-çıkış, mesai, kesinti ve tek tıkla izin kartı."""

    override_toggled = Signal(str, str)  # (date_iso, field_name)

    def __init__(self, rec: DayRecord, currency: str, parent=None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        date_iso = rec.day_date.isoformat()

        # Kart renk paleti
        if rec.status == "ABSENT":
            if rec.override.excuse_absent:
                bg, border, badge_bg, badge_fg = "#f1f5f9", "#64748b", "#e2e8f0", "#334155"
            else:
                bg, border, badge_bg, badge_fg = "#fef2f2", "#ef4444", "#fee2e2", "#b91c1c"
        elif rec.status == "HOLIDAY":
            bg, border, badge_bg, badge_fg = "#eef2ff", "#6366f1", "#e0e7ff", "#3730a3"
        elif rec.status == "HOLIDAY_WORK":
            bg, border, badge_bg, badge_fg = "#fffbeb", "#d97706", "#fef3c7", "#92400e"
        elif rec.status == "OVERNIGHT":
            bg, border, badge_bg, badge_fg = "#f5f3ff", "#7c3aed", "#ede9fe", "#5b21b6"
        elif rec.status in ("FORGOT_CHECKOUT", "FORGOT_CHECKIN"):
            bg, border, badge_bg, badge_fg = "#fff7ed", "#ea580c", "#ffedd5", "#9a3412"
        elif rec.status == "LATE_OR_EARLY":
            bg, border, badge_bg, badge_fg = "#fefce8", "#ca8a04", "#fef9c3", "#854d0e"
        else:
            bg, border, badge_bg, badge_fg = "#f0fdf4", "#16a34a", "#dcfce7", "#166534"

        self.setStyleSheet(
            f"""
            DayCardWidget {{
                background-color: {bg};
                border: 1.5px solid {border};
                border-radius: 10px;
            }}
            QLabel {{
                background: transparent;
                color: #0f172a;
            }}
            """
        )

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(12, 10, 12, 10)
        vbox.setSpacing(6)

        # Üst satır: Tarih + Durum Rozeti
        top_row = QHBoxLayout()
        day_title = f"{rec.day_date.day:02d} {TR_MONTHS[rec.day_date.month]} - {TR_WEEKDAYS[rec.day_date.weekday()]}"
        lbl_date = QLabel(day_title)
        lbl_date.setStyleSheet("font-weight: 700; font-size: 13px; color: #0f172a;")
        top_row.addWidget(lbl_date)
        top_row.addStretch()

        lbl_badge = QLabel(rec.status_label)
        lbl_badge.setStyleSheet(
            f"background-color: {badge_bg}; color: {badge_fg}; "
            "font-weight: 600; font-size: 11px; padding: 3px 8px; border-radius: 6px;"
        )
        top_row.addWidget(lbl_badge)
        vbox.addLayout(top_row)

        # Giriş / Çıkış Bilgisi
        if rec.check_in and rec.check_out:
            in_str = rec.check_in.strftime("%H:%M")
            out_str = rec.check_out.strftime("%H:%M")
            if rec.is_overnight:
                out_str += " (+1 gün)"
            elif rec.forgot_checkout:
                out_str += " (Otomatik)"
            if rec.forgot_checkin:
                in_str += " (Otomatik)"

            io_lbl = QLabel(
                f"<b>Giriş:</b> {in_str} &nbsp;&nbsp;|&nbsp;&nbsp; <b>Çıkış:</b> {out_str}"
            )
            io_lbl.setStyleSheet("font-size: 12px; color: #1e293b;")
            vbox.addWidget(io_lbl)

            dur_lbl = QLabel(f"<b>Çalışma:</b> {fmt_minutes(rec.worked_minutes)}")
            dur_lbl.setStyleSheet("font-size: 12px; color: #334155;")
            vbox.addWidget(dur_lbl)
        elif rec.status == "HOLIDAY":
            info = QLabel("Resmi tatil günü — çalışma kaydı yok.")
            info.setStyleSheet("font-size: 12px; color: #4338ca;")
            vbox.addWidget(info)
        elif rec.status == "ABSENT":
            info = QLabel("Bu gün için parmak izi kaydı bulunamadı.")
            info.setStyleSheet("font-size: 12px; color: #991b1b;")
            vbox.addWidget(info)

        # Detay metrikler (erken, geç, erken çıkış, mesai)
        details: list[str] = []
        if rec.early_arrival_minutes > 0:
            details.append(f"<span style='color:#047857;'>Erken Geliş: {fmt_minutes(rec.early_arrival_minutes)}</span>")
        if rec.late_minutes > 0:
            exc = " (İzinli)" if rec.override.excuse_late else ""
            details.append(f"<span style='color:#b91c1c;'>Geç Gelme: {fmt_minutes(rec.late_minutes)}{exc}</span>")
        if rec.early_leave_minutes > 0:
            exc = " (İzinli)" if rec.override.excuse_early_leave else ""
            details.append(f"<span style='color:#b45309;'>Erken Çıkış: {fmt_minutes(rec.early_leave_minutes)}{exc}</span>")
        if rec.overtime_minutes > 0:
            details.append(f"<span style='color:#6d28d9;'><b>Fazla Mesai: {fmt_minutes(rec.overtime_minutes)}</b></span>")

        if details:
            det_lbl = QLabel(" · ".join(details))
            det_lbl.setWordWrap(True)
            det_lbl.setStyleSheet("font-size: 11px;")
            vbox.addWidget(det_lbl)

        if rec.dropped_punches:
            drop_lbl = QLabel(
                f"Ardışık tekrar elendi: {', '.join(rec.dropped_punches)}"
            )
            drop_lbl.setStyleSheet("font-size: 10px; color: #64748b; font-style: italic;")
            vbox.addWidget(drop_lbl)

        # Finansal Etki
        money_parts: list[str] = []
        if rec.overtime_pay > 0:
            money_parts.append(f"<span style='color:#15803d;'>+{fmt_money(rec.overtime_pay, currency)}</span>")
        if rec.total_deduction > 0:
            money_parts.append(f"<span style='color:#b91c1c;'>-{fmt_money(rec.total_deduction, currency)}</span>")
        if money_parts:
            money_lbl = QLabel("<b>Etki:</b> " + " &nbsp;|&nbsp; ".join(money_parts))
            money_lbl.setStyleSheet("font-size: 11px;")
            vbox.addWidget(money_lbl)

        # Tek Tıkla İzinli / Kesintiyi Kaldır / Geri Getir Butonları
        btn_row = QHBoxLayout()
        btn_row.setSpacing(6)
        has_actions = False

        if rec.late_minutes > 0:
            has_actions = True
            btn = QPushButton(
                "Geç Kesintisini Geri Getir"
                if rec.override.excuse_late
                else "Geç Kalmayı İzinli Say"
            )
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                self._toggle_btn_style(rec.override.excuse_late)
            )
            btn.clicked.connect(partial(self.override_toggled.emit, date_iso, "excuse_late"))
            btn_row.addWidget(btn)

        if rec.early_leave_minutes > 0:
            has_actions = True
            btn = QPushButton(
                "Erken Çıkış Kesintisini Geri Getir"
                if rec.override.excuse_early_leave
                else "Erken Çıkışı İzinli Say"
            )
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                self._toggle_btn_style(rec.override.excuse_early_leave)
            )
            btn.clicked.connect(partial(self.override_toggled.emit, date_iso, "excuse_early_leave"))
            btn_row.addWidget(btn)

        if rec.status == "ABSENT":
            has_actions = True
            btn = QPushButton(
                "Devamsızlık Kesintisini Geri Getir"
                if rec.override.excuse_absent
                else "İzinli Say (Kesintiyi Kaldır)"
            )
            btn.setCursor(Qt.PointingHandCursor)
            btn.setStyleSheet(
                self._toggle_btn_style(rec.override.excuse_absent)
            )
            btn.clicked.connect(partial(self.override_toggled.emit, date_iso, "excuse_absent"))
            btn_row.addWidget(btn)

        if has_actions:
            vbox.addLayout(btn_row)
        vbox.addStretch()

    @staticmethod
    def _toggle_btn_style(is_excused: bool) -> str:
        if is_excused:
            return (
                "QPushButton { background-color: #e2e8f0; color: #1e293b; border: 1px solid #94a3b8; "
                "border-radius: 6px; padding: 4px 8px; font-size: 11px; font-weight: 600; }"
                "QPushButton:hover { background-color: #cbd5e1; }"
            )
        return (
            "QPushButton { background-color: #ffffff; color: #0f172a; border: 1px solid #cbd5e1; "
            "border-radius: 6px; padding: 4px 8px; font-size: 11px; font-weight: 600; }"
            "QPushButton:hover { background-color: #f1f5f9; }"
        )


class MainWindow(QMainWindow):
    """Personel Giriş-Çıkış ve Maaş Takip Ana Penceresi."""

    def __init__(self, app_dir: str, initial_excel: str = "") -> None:
        super().__init__()
        self.app_dir = app_dir
        self.storage = AppStorage(app_dir)
        self.settings: AppSettings = self.storage.get_settings()
        self.report: ParsedReport | None = None
        self.current_emp_id: str | None = None
        self.selected_week_idx: int | None = None
        self._rendered_card_count: int = 0
        self._updating_inputs = False

        self.setWindowTitle("Personel Giriş Çıkış & Maaş Takip")
        self.resize(1380, 860)
        self._setup_ui()

        candidate = initial_excel or self.storage.get_last_excel_path()
        if candidate and os.path.exists(candidate):
            self.load_excel(candidate)

    def _setup_ui(self) -> None:
        self.setStyleSheet(
            """
            QMainWindow { background-color: #f8fafc; }
            QPushButton {
                background-color: #2563eb; color: white; border: none;
                border-radius: 6px; padding: 7px 14px; font-weight: 600; font-size: 12px;
            }
            QPushButton:hover { background-color: #1d4ed8; }
            QPushButton#secondaryBtn {
                background-color: #ffffff; color: #0f172a; border: 1px solid #cbd5e1;
            }
            QPushButton#secondaryBtn:hover { background-color: #f1f5f9; }
            QLineEdit, QDoubleSpinBox, QComboBox {
                background-color: #ffffff; border: 1px solid #cbd5e1;
                border-radius: 6px; padding: 5px 8px; font-size: 12px; color: #0f172a;
            }
            """
        )

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(14, 12, 14, 12)
        root_layout.setSpacing(10)

        # Üst Araç Çubuğu
        toolbar = QHBoxLayout()
        self.lbl_file = QLabel("Excel dosyası seçilmedi")
        self.lbl_file.setStyleSheet("font-size: 12px; color: #334155; font-weight: 600;")
        toolbar.addWidget(self.lbl_file, stretch=1)

        self.lbl_period = QLabel("")
        self.lbl_period.setStyleSheet(
            "background-color: #e0f2fe; color: #0369a1; padding: 5px 10px; "
            "border-radius: 6px; font-weight: 700; font-size: 12px;"
        )
        toolbar.addWidget(self.lbl_period)

        btn_open = QPushButton("Excel Seç")
        btn_open.clicked.connect(self._on_pick_excel)
        toolbar.addWidget(btn_open)

        self.btn_print = QPushButton("Maaş Dağıtım Çıktısı")
        self.btn_print.setStyleSheet(
            "QPushButton { background-color: #16a34a; color: white; border: none; "
            "border-radius: 6px; padding: 7px 14px; font-weight: 600; font-size: 12px; }"
            "QPushButton:hover { background-color: #15803d; }"
        )
        self.btn_print.clicked.connect(self._on_open_payroll_print)
        toolbar.addWidget(self.btn_print)

        btn_settings = QPushButton("Ayarlar")
        btn_settings.setObjectName("secondaryBtn")
        btn_settings.clicked.connect(self._on_open_settings)
        toolbar.addWidget(btn_settings)

        btn_refresh = QPushButton("Yenile")
        btn_refresh.setObjectName("secondaryBtn")
        btn_refresh.clicked.connect(self._on_refresh)
        toolbar.addWidget(btn_refresh)

        root_layout.addLayout(toolbar)

        # Ana Bölücü (Sol Personel Listesi | Sağ Detay)
        splitter = QSplitter(Qt.Horizontal)

        # Sol Panel
        left_panel = QFrame()
        left_panel.setMaximumWidth(340)
        left_panel.setMinimumWidth(260)
        left_panel.setStyleSheet(
            "QFrame { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; }"
        )
        left_vbox = QVBoxLayout(left_panel)
        left_vbox.setContentsMargins(10, 10, 10, 10)
        left_vbox.setSpacing(8)

        self.search_input = QLineEdit()
        self.search_input.setPlaceholderText("Personel ara (isim veya ID)...")
        self.search_input.textChanged.connect(self._populate_employee_list)
        left_vbox.addWidget(self.search_input)

        self.filter_combo = QComboBox()
        self.filter_combo.addItem("Tüm Personel", "all")
        self.filter_combo.addItem("Sadece İşe Gelenler", "active")
        self.filter_combo.currentIndexChanged.connect(self._populate_employee_list)
        left_vbox.addWidget(self.filter_combo)

        self.emp_list = QListWidget()
        self.emp_list.setStyleSheet(
            """
            QListWidget { border: none; outline: none; }
            QListWidget::item {
                padding: 8px 10px; border-bottom: 1px solid #f1f5f9; border-radius: 6px;
            }
            QListWidget::item:selected {
                background-color: #eff6ff; color: #1d4ed8; font-weight: 700;
            }
            """
        )
        self.emp_list.currentItemChanged.connect(self._on_employee_selected)
        left_vbox.addWidget(self.emp_list)

        splitter.addWidget(left_panel)

        # Sağ Panel
        right_panel = QWidget()
        right_vbox = QVBoxLayout(right_panel)
        right_vbox.setContentsMargins(6, 0, 0, 0)
        right_vbox.setSpacing(10)

        # Personel Maaş & Özet Kartı
        summary_card = QFrame()
        summary_card.setStyleSheet(
            "QFrame { background-color: #ffffff; border: 1px solid #e2e8f0; border-radius: 10px; }"
        )
        sum_vbox = QVBoxLayout(summary_card)
        sum_vbox.setContentsMargins(14, 12, 14, 12)
        sum_vbox.setSpacing(10)

        # Başlık + Maaş/Avans Girişleri
        header_row = QHBoxLayout()
        self.lbl_emp_title = QLabel("Personel Seçiniz")
        self.lbl_emp_title.setStyleSheet("font-size: 18px; font-weight: 800; color: #0f172a;")
        header_row.addWidget(self.lbl_emp_title)
        header_row.addStretch()

        lbl_sal = QLabel("Aylık Maaş:")
        lbl_sal.setStyleSheet("font-weight: 600; color: #334155;")
        self.salary_spin = QDoubleSpinBox()
        self.salary_spin.setRange(0, 10_000_000)
        self.salary_spin.setDecimals(2)
        self.salary_spin.setSingleStep(500)
        self.salary_spin.setMinimumWidth(130)
        self.salary_spin.valueChanged.connect(self._on_salary_or_advance_changed)

        lbl_adv = QLabel("Avans:")
        lbl_adv.setStyleSheet("font-weight: 600; color: #334155;")
        self.advance_spin = QDoubleSpinBox()
        self.advance_spin.setRange(0, 10_000_000)
        self.advance_spin.setDecimals(2)
        self.advance_spin.setSingleStep(100)
        self.advance_spin.setMinimumWidth(120)
        self.advance_spin.valueChanged.connect(self._on_salary_or_advance_changed)

        header_row.addWidget(lbl_sal)
        header_row.addWidget(self.salary_spin)
        header_row.addSpacing(8)
        header_row.addWidget(lbl_adv)
        header_row.addWidget(self.advance_spin)
        sum_vbox.addLayout(header_row)

        # Özet Metrik Kutuları
        metrics_row = QHBoxLayout()
        metrics_row.setSpacing(10)
        self.metric_labels: dict[str, QLabel] = {}
        metric_defs = [
            ("daily", "Günlük Ücret", "#f8fafc", "#0f172a"),
            ("hourly", "Saatlik Ücret", "#f8fafc", "#0f172a"),
            ("worked", "Toplam Çalışma", "#f8fafc", "#0f172a"),
            ("overtime", "Fazla Mesai", "#f0fdf4", "#15803d"),
            ("deduction", "Toplam Kesinti", "#fef2f2", "#b91c1c"),
            ("net", "Ödenecek Net Maaş", "#eff6ff", "#1d4ed8"),
        ]
        for key, title, bg, fg in metric_defs:
            box = QFrame()
            box.setStyleSheet(
                f"QFrame {{ background-color: {bg}; border: 1px solid #e2e8f0; border-radius: 8px; }}"
            )
            b_lay = QVBoxLayout(box)
            b_lay.setContentsMargins(10, 6, 10, 6)
            b_lay.setSpacing(2)
            t_lbl = QLabel(title)
            t_lbl.setStyleSheet("font-size: 11px; color: #64748b; border: none;")
            v_lbl = QLabel("-")
            v_lbl.setStyleSheet(f"font-size: 14px; font-weight: 800; color: {fg}; border: none;")
            b_lay.addWidget(t_lbl)
            b_lay.addWidget(v_lbl)
            self.metric_labels[key] = v_lbl
            metrics_row.addWidget(box)

        sum_vbox.addLayout(metrics_row)
        right_vbox.addWidget(summary_card)

        # Hafta Filtre Çubuğu
        self.week_bar_layout = QHBoxLayout()
        self.week_bar_layout.setSpacing(6)
        right_vbox.addLayout(self.week_bar_layout)

        # Günlük Kartlar Izgarası (Haftalara göre gruplanmış, Scrollable)
        self.scroll_area = QScrollArea()
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setStyleSheet("QScrollArea { border: none; background: transparent; }")
        self.cards_container = QWidget()
        self.weeks_vbox = QVBoxLayout(self.cards_container)
        self.weeks_vbox.setContentsMargins(0, 0, 6, 6)
        self.weeks_vbox.setSpacing(14)
        self.scroll_area.setWidget(self.cards_container)
        right_vbox.addWidget(self.scroll_area, stretch=1)

        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)

        root_layout.addWidget(splitter, stretch=1)

    def load_excel(self, path: str) -> None:
        try:
            report = parse_attendance_excel(path)
        except Exception as exc:
            QMessageBox.critical(self, "Excel Okuma Hatası", str(exc))
            return

        self.report = report
        self.storage.set_last_excel_path(path)
        self.lbl_file.setText(f"Dosya: {path}")
        self.lbl_period.setText(
            f"{report.start_date.strftime('%d.%m.%Y')} - {report.end_date.strftime('%d.%m.%Y')} ({len(report.dates)} Gün)"
        )
        self._populate_employee_list()
        if self.emp_list.count() > 0:
            self.emp_list.setCurrentRow(0)

    def _on_pick_excel(self) -> None:
        start_dir = os.path.dirname(self.storage.get_last_excel_path() or self.app_dir)
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Personel Giriş-Çıkış Excel Dosyasını Seç",
            start_dir,
            "Excel Dosyaları (*.xls *.xlsx *.xlsm)",
        )
        if path:
            self.load_excel(path)

    def _on_open_settings(self) -> None:
        dlg = SettingsDialog(self.settings, self)
        if dlg.exec():
            self.settings = dlg.get_settings()
            self.storage.set_settings(self.settings)
            self._populate_employee_list()
            self._render_current_employee()

    def _on_open_payroll_print(self) -> None:
        if not self.report:
            QMessageBox.information(self, "Bilgi", "Önce bir Excel dosyası yükleyin.")
            return
        summaries: list[PayrollSummary] = []
        for emp in self.report.employees:
            s = self._compute_for_employee(emp.emp_id)
            if s is not None:
                summaries.append(s)
        dlg = PayrollPrintDialog(summaries, self.report, self.settings, self)
        dlg.exec()

    def _on_refresh(self) -> None:
        if self.report and os.path.exists(self.report.file_path):
            prev_id = self.current_emp_id
            self.load_excel(self.report.file_path)
            if prev_id:
                for i in range(self.emp_list.count()):
                    if self.emp_list.item(i).data(Qt.UserRole) == prev_id:
                        self.emp_list.setCurrentRow(i)
                        break

    def _compute_for_employee(self, emp_id: str) -> PayrollSummary | None:
        if not self.report:
            return None
        emp = next((e for e in self.report.employees if e.emp_id == emp_id), None)
        if not emp:
            return None
        sal = self.storage.get_salary(emp.emp_id)
        adv = self.storage.get_advance(self.report.month_key, emp.emp_id)
        ovs = self.storage.get_overrides(self.report.month_key, emp.emp_id)
        return compute_employee_payroll(emp, self.report.dates, self.settings, sal, adv, ovs)

    def _populate_employee_list(self) -> None:
        if not self.report:
            return
        prev_id = self.current_emp_id
        query = self.search_input.text().strip().lower()
        mode = self.filter_combo.currentData()

        self.emp_list.blockSignals(True)
        self.emp_list.clear()

        for emp in self.report.employees:
            if query and query not in emp.name.lower() and query not in emp.emp_id.lower():
                continue
            summary = self._compute_for_employee(emp.emp_id)
            if not summary:
                continue
            if mode == "active" and summary.attended_days == 0:
                continue

            net_txt = fmt_money(summary.net_salary, self.settings.currency) if summary.monthly_salary > 0 else "-"
            item = QListWidgetItem(
                f"[{emp.emp_id}] {emp.name}\nKatılım: {summary.attended_days} gün  |  Net: {net_txt}"
            )
            item.setData(Qt.UserRole, emp.emp_id)
            if summary.attended_days == 0:
                item.setForeground(QColor("#94a3b8"))
            self.emp_list.addItem(item)

        self.emp_list.blockSignals(False)
        if prev_id:
            for i in range(self.emp_list.count()):
                if self.emp_list.item(i).data(Qt.UserRole) == prev_id:
                    self.emp_list.setCurrentRow(i)
                    return
        if self.emp_list.count() > 0:
            self.emp_list.setCurrentRow(0)

    def _on_employee_selected(self, current: QListWidgetItem | None, _prev=None) -> None:
        if not current:
            return
        self.current_emp_id = str(current.data(Qt.UserRole))
        self._render_current_employee()

    def _on_salary_or_advance_changed(self) -> None:
        if self._updating_inputs or not self.report or not self.current_emp_id:
            return
        self.storage.set_salary(self.current_emp_id, self.salary_spin.value())
        self.storage.set_advance(self.report.month_key, self.current_emp_id, self.advance_spin.value())
        self._render_current_employee()
        # Soldaki seçili satırın net maaş metnini güncelle
        cur_item = self.emp_list.currentItem()
        if cur_item:
            summary = self._compute_for_employee(self.current_emp_id)
            if summary:
                net_txt = fmt_money(summary.net_salary, self.settings.currency) if summary.monthly_salary > 0 else "-"
                cur_item.setText(
                    f"[{summary.emp_id}] {summary.name}\nKatılım: {summary.attended_days} gün  |  Net: {net_txt}"
                )

    def _on_card_override_toggled(self, date_iso: str, field_name: str) -> None:
        if not self.report or not self.current_emp_id:
            return
        ovs = self.storage.get_overrides(self.report.month_key, self.current_emp_id)
        ov = ovs.get(date_iso, DayOverride())
        setattr(ov, field_name, not getattr(ov, field_name))
        self.storage.set_override(self.report.month_key, self.current_emp_id, date_iso, ov)
        self._render_current_employee()

    def _render_current_employee(self) -> None:
        if not self.report or not self.current_emp_id:
            return
        summary = self._compute_for_employee(self.current_emp_id)
        if not summary:
            return

        cur = self.settings.currency
        self._updating_inputs = True
        self.salary_spin.setSuffix(f" {cur}")
        self.advance_spin.setSuffix(f" {cur}")
        self.salary_spin.setValue(summary.monthly_salary)
        self.advance_spin.setValue(summary.advance)
        self._updating_inputs = False

        dept_txt = f" · Departman: {summary.department}" if summary.department else ""
        self.lbl_emp_title.setText(f"{summary.name} (ID: {summary.emp_id}){dept_txt}")

        self.metric_labels["daily"].setText(fmt_money(summary.daily_rate, cur))
        self.metric_labels["hourly"].setText(fmt_money(summary.hourly_rate, cur))
        self.metric_labels["worked"].setText(
            f"{fmt_minutes(summary.total_worked_minutes)} ({summary.attended_days} gün)"
        )
        self.metric_labels["overtime"].setText(
            f"+{fmt_money(summary.overtime_pay, cur)} ({fmt_minutes(summary.total_overtime_minutes)})"
        )
        self.metric_labels["deduction"].setText(
            f"-{fmt_money(summary.total_deduction, cur)}"
        )
        self.metric_labels["net"].setText(fmt_money(summary.net_salary, cur))

        # Haftalara böl ve filtre çubuğunu güncelle
        weeks = group_records_by_week(summary.day_records, self.settings.holidays_weekdays)
        if self.selected_week_idx is not None and self.selected_week_idx >= len(weeks):
            self.selected_week_idx = None
        self._rebuild_week_bar(weeks)

        # Önceki hafta bloklarını temizle
        self._clear_layout(self.weeks_vbox)
        self._rendered_card_count = 0

        cols = 3
        for w_idx, week_recs in enumerate(weeks):
            if self.selected_week_idx is not None and w_idx != self.selected_week_idx:
                continue

            first_d = week_recs[0].day_date
            last_d = week_recs[-1].day_date
            range_txt = f"{first_d.day:02d} {TR_MONTHS[first_d.month]} – {last_d.day:02d} {TR_MONTHS[last_d.month]}"

            w_attended = sum(1 for r in week_recs if r.check_in is not None)
            w_worked = sum(r.worked_minutes for r in week_recs)
            w_ot = sum(r.overtime_minutes for r in week_recs)
            w_ded = sum(r.total_deduction for r in week_recs)

            header_frame = QFrame()
            header_frame.setStyleSheet(
                "QFrame { background-color: #f1f5f9; border: 1px solid #cbd5e1; border-radius: 8px; }"
            )
            h_lay = QHBoxLayout(header_frame)
            h_lay.setContentsMargins(12, 7, 12, 7)

            lbl_w_title = QLabel(f"{w_idx + 1}. Hafta  ·  {range_txt}")
            lbl_w_title.setStyleSheet(
                "font-weight: 800; font-size: 13px; color: #0f172a; border: none; background: transparent;"
            )
            h_lay.addWidget(lbl_w_title)
            h_lay.addStretch()

            summary_parts = [
                f"<b>Katılım:</b> {w_attended}/{len(week_recs)} gün",
                f"<b>Çalışma:</b> {fmt_minutes(w_worked)}",
            ]
            if w_ot > 0:
                summary_parts.append(
                    f"<span style='color:#6d28d9;'><b>Mesai:</b> +{fmt_minutes(w_ot)}</span>"
                )
            if w_ded > 0:
                summary_parts.append(
                    f"<span style='color:#b91c1c;'><b>Kesinti:</b> -{fmt_money(w_ded, cur)}</span>"
                )
            lbl_w_sum = QLabel(" &nbsp;|&nbsp; ".join(summary_parts))
            lbl_w_sum.setStyleSheet(
                "font-size: 12px; color: #334155; border: none; background: transparent;"
            )
            h_lay.addWidget(lbl_w_sum)
            self.weeks_vbox.addWidget(header_frame)

            grid_widget = QWidget()
            grid = QGridLayout(grid_widget)
            grid.setContentsMargins(0, 0, 0, 0)
            grid.setSpacing(10)
            for idx, rec in enumerate(week_recs):
                card = DayCardWidget(rec, cur)
                card.override_toggled.connect(self._on_card_override_toggled)
                grid.addWidget(card, idx // cols, idx % cols)
                self._rendered_card_count += 1
            self.weeks_vbox.addWidget(grid_widget)

        self.weeks_vbox.addStretch()

    def _clear_layout(self, layout) -> None:
        while layout.count():
            item = layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _rebuild_week_bar(self, weeks: list[list[DayRecord]]) -> None:
        self._clear_layout(self.week_bar_layout)

        def make_btn(text: str, w_idx: int | None) -> QPushButton:
            btn = QPushButton(text)
            btn.setCursor(Qt.PointingHandCursor)
            is_active = self.selected_week_idx == w_idx
            if is_active:
                btn.setStyleSheet(
                    "QPushButton { background-color: #1d4ed8; color: white; border: none; "
                    "border-radius: 6px; padding: 5px 12px; font-weight: 700; font-size: 12px; }"
                )
            else:
                btn.setStyleSheet(
                    "QPushButton { background-color: #ffffff; color: #334155; border: 1px solid #cbd5e1; "
                    "border-radius: 6px; padding: 5px 12px; font-weight: 600; font-size: 12px; }"
                    "QPushButton:hover { background-color: #f1f5f9; }"
                )
            btn.clicked.connect(partial(self._on_week_selected, w_idx))
            return btn

        self.week_bar_layout.addWidget(make_btn("Tümü", None))
        for idx, week_recs in enumerate(weeks):
            d1, d2 = week_recs[0].day_date, week_recs[-1].day_date
            label = f"{idx + 1}. Hafta ({d1.day:02d}-{d2.day:02d})"
            self.week_bar_layout.addWidget(make_btn(label, idx))
        self.week_bar_layout.addStretch()

    def _on_week_selected(self, w_idx: int | None) -> None:
        self.selected_week_idx = w_idx
        self._render_current_employee()
