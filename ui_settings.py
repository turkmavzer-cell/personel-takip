from __future__ import annotations

from PySide6.QtCore import QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QDoubleSpinBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QTimeEdit,
    QVBoxLayout,
)

from models import AppSettings

WEEKDAY_NAMES = [
    (0, "Pazartesi"),
    (1, "Salı"),
    (2, "Çarşamba"),
    (3, "Perşembe"),
    (4, "Cuma"),
    (5, "Cumartesi"),
    (6, "Pazar"),
]


class SettingsDialog(QDialog):
    """Mesai saatleri, çarpanlar, resmi tatil günleri ve filtre ayarları penceresi."""

    def __init__(self, settings: AppSettings, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Uygulama Ayarları")
        self.setMinimumWidth(520)
        self._settings = settings

        layout = QVBoxLayout(self)
        layout.setSpacing(12)

        # 1. Mesai ve Ücret Çarpanları
        work_group = QGroupBox("Mesai Saatleri ve Çarpanlar")
        work_form = QFormLayout(work_group)

        self.work_start_edit = QTimeEdit()
        self.work_start_edit.setDisplayFormat("HH:mm")
        self.work_start_edit.setTime(QTime.fromString(settings.work_start, "HH:mm"))
        work_form.addRow("İşe Başlama Saati:", self.work_start_edit)

        self.work_end_edit = QTimeEdit()
        self.work_end_edit.setDisplayFormat("HH:mm")
        self.work_end_edit.setTime(QTime.fromString(settings.work_end, "HH:mm"))
        work_form.addRow("Mesai Bitiş Saati:", self.work_end_edit)

        self.overtime_spin = QDoubleSpinBox()
        self.overtime_spin.setRange(0.5, 10.0)
        self.overtime_spin.setSingleStep(0.25)
        self.overtime_spin.setDecimals(2)
        self.overtime_spin.setSuffix(" x")
        self.overtime_spin.setValue(settings.overtime_multiplier)
        work_form.addRow("Fazla Mesai Çarpanı:", self.overtime_spin)

        penalty_row = QHBoxLayout()
        self.penalty_enabled_cb = QCheckBox("Kesinti çarpanını uygula (Geç / Erken / İzinsiz)")
        self.penalty_enabled_cb.setChecked(settings.apply_penalty_multiplier)
        self.penalty_spin = QDoubleSpinBox()
        self.penalty_spin.setRange(0.5, 10.0)
        self.penalty_spin.setSingleStep(0.25)
        self.penalty_spin.setDecimals(2)
        self.penalty_spin.setSuffix(" x")
        self.penalty_spin.setValue(settings.penalty_multiplier)
        self.penalty_spin.setEnabled(settings.apply_penalty_multiplier)
        self.penalty_enabled_cb.toggled.connect(self.penalty_spin.setEnabled)
        penalty_row.addWidget(self.penalty_enabled_cb)
        penalty_row.addWidget(self.penalty_spin)
        work_form.addRow("Kesinti Çarpanı:", penalty_row)

        layout.addWidget(work_group)

        # 2. Resmi Tatil Günleri
        holiday_group = QGroupBox("Resmi Tatil Günleri (Ülke / İşletme Düzeni)")
        holiday_vbox = QVBoxLayout(holiday_group)

        preset_row = QHBoxLayout()
        btn_egypt = QPushButton("Mısır (Sadece Cuma)")
        btn_egypt.clicked.connect(lambda: self._apply_holiday_preset([4]))
        btn_tr = QPushButton("Türkiye / Avrupa (Cmt - Paz)")
        btn_tr.clicked.connect(lambda: self._apply_holiday_preset([5, 6]))
        btn_clear = QPushButton("Tümünü Temizle")
        btn_clear.clicked.connect(lambda: self._apply_holiday_preset([]))
        preset_row.addWidget(btn_egypt)
        preset_row.addWidget(btn_tr)
        preset_row.addWidget(btn_clear)
        holiday_vbox.addLayout(preset_row)

        days_row = QHBoxLayout()
        self.holiday_cbs: dict[int, QCheckBox] = {}
        for wd_idx, wd_name in WEEKDAY_NAMES:
            cb = QCheckBox(wd_name)
            cb.setChecked(wd_idx in settings.holidays_weekdays)
            self.holiday_cbs[wd_idx] = cb
            days_row.addWidget(cb)
        holiday_vbox.addLayout(days_row)

        layout.addWidget(holiday_group)

        # 3. Parmak İzi & Hesaplama Ayarları
        adv_group = QGroupBox("Parmak İzi Filtresi ve Maaş Hesaplama")
        adv_form = QFormLayout(adv_group)

        self.dedup_spin = QSpinBox()
        self.dedup_spin.setRange(0, 60)
        self.dedup_spin.setSuffix(" dk")
        self.dedup_spin.setValue(settings.dedup_minutes)
        adv_form.addRow("Ardışık Yanlış Parmak İzi Filtresi:", self.dedup_spin)

        self.overnight_edit = QTimeEdit()
        self.overnight_edit.setDisplayFormat("HH:mm")
        self.overnight_edit.setTime(QTime.fromString(settings.overnight_cutoff, "HH:mm"))
        adv_form.addRow("Gece Mesaisi Çıkış Sınırı (Ertesi Gün):", self.overnight_edit)

        self.grace_spin = QSpinBox()
        self.grace_spin.setRange(0, 60)
        self.grace_spin.setSuffix(" dk")
        self.grace_spin.setValue(settings.late_grace_minutes)
        adv_form.addRow("Geç Kalma Toleransı:", self.grace_spin)

        self.currency_combo = QComboBox()
        self.currency_combo.addItems(["EGP", "TL", "USD", "EUR"])
        idx_cur = self.currency_combo.findText(settings.currency)
        if idx_cur >= 0:
            self.currency_combo.setCurrentIndex(idx_cur)
        adv_form.addRow("Para Birimi:", self.currency_combo)

        self.basis_combo = QComboBox()
        self.basis_combo.addItem("Sabit 30 Gün (Maaş / 30)", "fixed_30")
        self.basis_combo.addItem("Ayın Toplam Gün Sayısı", "month_days")
        self.basis_combo.addItem("Sadece Çalışma Günleri (Tatil Hariç)", "work_days")
        idx_bas = self.basis_combo.findData(settings.daily_basis)
        if idx_bas >= 0:
            self.basis_combo.setCurrentIndex(idx_bas)
        adv_form.addRow("Günlük Ücret Hesabı:", self.basis_combo)

        hint = QLabel(
            "Not: Tatil gününde çalışan personel tüm çalıştığı süre için fazla mesai çarpanıyla ücretlendirilir."
        )
        hint.setStyleSheet("color: #64748b; font-size: 11px;")
        hint.setWordWrap(True)
        adv_form.addRow(hint)

        layout.addWidget(adv_group)

        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Kaydet ve Uygula")
        buttons.button(QDialogButtonBox.Cancel).setText("İptal")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _apply_holiday_preset(self, weekdays: list[int]) -> None:
        for wd_idx, cb in self.holiday_cbs.items():
            cb.setChecked(wd_idx in weekdays)

    def get_settings(self) -> AppSettings:
        holidays = [wd for wd, cb in self.holiday_cbs.items() if cb.isChecked()]
        return AppSettings(
            work_start=self.work_start_edit.time().toString("HH:mm"),
            work_end=self.work_end_edit.time().toString("HH:mm"),
            overtime_multiplier=round(self.overtime_spin.value(), 2),
            apply_penalty_multiplier=self.penalty_enabled_cb.isChecked(),
            penalty_multiplier=round(self.penalty_spin.value(), 2),
            holidays_weekdays=holidays,
            dedup_minutes=self.dedup_spin.value(),
            overnight_cutoff=self.overnight_edit.time().toString("HH:mm"),
            late_grace_minutes=self.grace_spin.value(),
            currency=self.currency_combo.currentText(),
            daily_basis=str(self.basis_combo.currentData()),
        )
