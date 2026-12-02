from __future__ import annotations

import html
import os
from datetime import datetime

from PySide6.QtCore import QMarginsF, QSizeF, Qt
from PySide6.QtGui import QPageLayout, QPageSize, QTextDocument
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrintPreviewWidget
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from models import AppSettings, ParsedReport, PayrollSummary


def _fmt_money(val: float) -> str:
    return f"{val:,.2f}".replace(",", " ")


def _fmt_hours(mins: int) -> str:
    h, m = divmod(max(0, int(mins)), 60)
    if h > 0 and m > 0:
        return f"{h}s {m}dk"
    if h > 0:
        return f"{h}s"
    return f"{m}dk"


def build_payroll_html(
    summaries: list[PayrollSummary],
    report: ParsedReport,
    settings: AppSettings,
) -> str:
    """Tek A4 yatay sayfaya sığacak düzenli Maaş Dağıtım Listesi HTML'i üretir."""
    n = len(summaries)
    if n <= 16:
        font_pt = 9.0
        cell_pad = "5px 6px"
        hdr_mb = "8px"
    elif n <= 24:
        font_pt = 8.0
        cell_pad = "3.5px 5px"
        hdr_mb = "6px"
    else:
        font_pt = 7.0
        cell_pad = "2.5px 4px"
        hdr_mb = "4px"

    cur = html.escape(settings.currency)
    period_str = f"{report.start_date.strftime('%d.%m.%Y')} - {report.end_date.strftime('%d.%m.%Y')}"
    printed_at = datetime.now().strftime("%d.%m.%Y %H:%M")
    penalty_txt = (
        f"{settings.penalty_multiplier:g}x" if settings.apply_penalty_multiplier else "1x"
    )
    rules_str = (
        f"Mesai: {settings.work_start} - {settings.work_end} &nbsp;|&nbsp; "
        f"Fazla Mesai: {settings.overtime_multiplier:g}x &nbsp;|&nbsp; "
        f"Kesinti Çarpanı: {penalty_txt} &nbsp;|&nbsp; "
        f"Para Birimi: {cur}"
    )

    rows_html: list[str] = []
    sum_salary = 0.0
    sum_overtime = 0.0
    sum_deduction = 0.0
    sum_advance = 0.0
    sum_net = 0.0
    sum_debt = 0.0

    for idx, s in enumerate(summaries, 1):
        sum_salary += s.monthly_salary
        sum_overtime += s.overtime_pay
        sum_deduction += s.total_deduction
        sum_advance += s.advance
        if s.net_salary >= 0:
            sum_net += s.net_salary
            net_cell = f'<td class="r net"><b>{_fmt_money(s.net_salary)} {cur}</b></td>'
        else:
            sum_debt += abs(s.net_salary)
            net_cell = f'<td class="r ded"><b>{_fmt_money(s.net_salary)} {cur} (Borç)</b></td>'

        ot_str = (
            f"+{_fmt_money(s.overtime_pay)} ({_fmt_hours(s.total_overtime_minutes)})"
            if s.overtime_pay > 0 or s.total_overtime_minutes > 0
            else "-"
        )
        ded_str = f"-{_fmt_money(s.total_deduction)}" if s.total_deduction > 0 else "-"
        adv_str = f"-{_fmt_money(s.advance)}" if s.advance > 0 else "-"
        bg_row = "#ffffff" if idx % 2 == 1 else "#f8fafc"

        rows_html.append(
            f"""
            <tr style="background-color:{bg_row};">
                <td class="c">{idx}</td>
                <td class="c">{html.escape(s.emp_id)}</td>
                <td class="l"><b>{html.escape(s.name)}</b></td>
                <td class="c">{s.attended_days}g / {s.absent_days} yok</td>
                <td class="r">{_fmt_money(s.monthly_salary)}</td>
                <td class="r ot">{ot_str}</td>
                <td class="r ded">{ded_str}</td>
                <td class="r ded">{adv_str}</td>
                {net_cell}
                <td class="sig"></td>
            </tr>
            """
        )

    debt_note_html = (
        f'<div style="margin-top:4px; font-size:{max(6.5, font_pt - 1)}pt; color:#b91c1c;">'
        f'Not: Borçlu (eksi bakiyeli) personellerin toplam -{_fmt_money(sum_debt)} {cur} bakiyesi '
        f'dağıtılacak net maaş toplamından düşülmemiştir.'
        f'</div>'
        if sum_debt > 0
        else ""
    )

    table_rows = "\n".join(rows_html) if rows_html else (
        '<tr><td colspan="10" class="c">Gösterilecek personel kaydı yok.</td></tr>'
    )

    return f"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
  body {{
    font-family: 'Segoe UI', Arial, sans-serif;
    color: #0f172a;
    margin: 0;
    padding: 0;
    font-size: {font_pt}pt;
  }}
  .header {{
    width: 100%;
    border-bottom: 2px solid #1e293b;
    padding-bottom: 4px;
    margin-bottom: {hdr_mb};
  }}
  .title {{
    font-size: {font_pt + 5}pt;
    font-weight: bold;
    color: #0f172a;
    margin: 0;
  }}
  .meta {{
    font-size: {max(6.5, font_pt - 1)}pt;
    color: #475569;
    margin-top: 2px;
  }}
  table.data {{
    width: 100%;
    border-collapse: collapse;
    margin-top: 2px;
  }}
  table.data th {{
    background-color: #1e293b;
    color: #ffffff;
    font-weight: bold;
    padding: {cell_pad};
    border: 1px solid #334155;
    text-align: center;
    font-size: {max(6.5, font_pt - 0.5)}pt;
  }}
  table.data td {{
    padding: {cell_pad};
    border: 1px solid #cbd5e1;
    font-size: {font_pt}pt;
  }}
  .c {{ text-align: center; }}
  .l {{ text-align: left; }}
  .r {{ text-align: right; }}
  .ot {{ color: #15803d; }}
  .ded {{ color: #b91c1c; }}
  .net {{ color: #1d4ed8; background-color: #eff6ff; }}
  .sig {{ width: 90px; }}
  tr.total td {{
    background-color: #e2e8f0;
    font-weight: bold;
    border-top: 2px solid #1e293b;
    color: #0f172a;
  }}
  .footer {{
    width: 100%;
    margin-top: 10px;
    font-size: {max(7.0, font_pt - 0.5)}pt;
    color: #334155;
  }}
  .footer td {{
    width: 50%;
    text-align: center;
    padding-top: 12px;
  }}
</style>
</head>
<body>
  <table class="header" cellspacing="0" cellpadding="0">
    <tr>
      <td style="text-align:left; vertical-align:bottom;">
        <div class="title">MAAŞ DAĞITIM LİSTESİ</div>
        <div class="meta">{rules_str}</div>
      </td>
      <td style="text-align:right; vertical-align:bottom;">
        <div class="meta"><b>Dönem:</b> {period_str}</div>
        <div class="meta"><b>Çıktı Tarihi:</b> {printed_at} &nbsp;|&nbsp; <b>Personel:</b> {n}</div>
      </td>
    </tr>
  </table>

  <table class="data">
    <thead>
      <tr>
        <th style="width:26px;">No</th>
        <th style="width:36px;">ID</th>
        <th>Personel Adı</th>
        <th style="width:72px;">Katılım</th>
        <th style="width:82px;">Aylık Maaş</th>
        <th style="width:118px;">Fazla Mesai</th>
        <th style="width:82px;">Kesintiler</th>
        <th style="width:76px;">Avans</th>
        <th style="width:105px;">Ödenecek Net</th>
        <th style="width:90px;">İmza</th>
      </tr>
    </thead>
    <tbody>
      {table_rows}
      <tr class="total">
        <td colspan="4" class="r">GENEL TOPLAM</td>
        <td class="r">{_fmt_money(sum_salary)}</td>
        <td class="r ot">+{_fmt_money(sum_overtime)}</td>
        <td class="r ded">-{_fmt_money(sum_deduction)}</td>
        <td class="r ded">-{_fmt_money(sum_advance)}</td>
        <td class="r" style="color:#1d4ed8;">{_fmt_money(sum_net)} {cur}</td>
        <td></td>
      </tr>
    </tbody>
  </table>
  {debt_note_html}

  <table class="footer" cellspacing="0" cellpadding="0">
    <tr>
      <td>Hazırlayan<br><br>_________________________</td>
      <td>Onaylayan<br><br>_________________________</td>
    </tr>
  </table>
</body>
</html>
"""


def create_a4_printer(pdf_path: str = "") -> QPrinter:
    """Tek sayfa A4 Yatay yazıcı/PDF nesnesi oluşturur."""
    printer = QPrinter(QPrinter.HighResolution)
    if pdf_path:
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(pdf_path)
    layout = QPageLayout(
        QPageSize(QPageSize.A4),
        QPageLayout.Landscape,
        QMarginsF(8, 8, 8, 8),
        QPageLayout.Millimeter,
    )
    printer.setPageLayout(layout)
    return printer


def render_to_printer(html_text: str, printer: QPrinter, do_print: bool = True) -> int:
    """HTML içeriğini yazıcıya/PDF'e basar ve sayfa sayısını döndürür."""
    doc = QTextDocument()
    doc.documentLayout().setPaintDevice(printer)
    rect = printer.pageRect(QPrinter.DevicePixel)
    doc.setPageSize(QSizeF(rect.width(), rect.height()))
    doc.setHtml(html_text)
    page_count = doc.pageCount()
    if do_print:
        doc.print_(printer)
    return page_count


class PayrollPrintDialog(QDialog):
    """Tek sayfa A4 Maaş Dağıtım Çıktısı önizleme, yazdırma ve PDF kaydetme penceresi."""

    def __init__(
        self,
        summaries: list[PayrollSummary],
        report: ParsedReport,
        settings: AppSettings,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Maaş Dağıtım Çıktısı (A4)")
        self.resize(1120, 760)
        self.all_summaries = summaries
        self.report = report
        self.settings = settings

        self.printer = create_a4_printer()

        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(12, 10, 12, 10)
        vbox.setSpacing(8)

        # Üst araç çubuğu
        bar = QHBoxLayout()
        self.hide_inactive_cb = QCheckBox("Giriş-çıkış kaydı bulunmayan personeli gizle")
        self.hide_inactive_cb.setChecked(True)
        self.hide_inactive_cb.toggled.connect(self._refresh_preview)
        bar.addWidget(self.hide_inactive_cb)
        bar.addStretch()

        btn_print = QPushButton("Yazdır")
        btn_print.clicked.connect(self._on_print)
        bar.addWidget(btn_print)

        btn_pdf = QPushButton("PDF Olarak Kaydet")
        btn_pdf.setStyleSheet(
            "QPushButton { background-color: #16a34a; color: white; border: none; "
            "border-radius: 6px; padding: 7px 14px; font-weight: 600; font-size: 12px; }"
            "QPushButton:hover { background-color: #15803d; }"
        )
        btn_pdf.clicked.connect(self._on_save_pdf)
        bar.addWidget(btn_pdf)

        btn_close = QPushButton("Kapat")
        btn_close.setObjectName("secondaryBtn")
        btn_close.clicked.connect(self.reject)
        bar.addWidget(btn_close)

        vbox.addLayout(bar)

        self.preview = QPrintPreviewWidget(self.printer, self)
        self.preview.paintRequested.connect(self._on_paint_requested)
        vbox.addWidget(self.preview, stretch=1)

    def _filtered_summaries(self) -> list[PayrollSummary]:
        if not self.hide_inactive_cb.isChecked():
            return self.all_summaries
        return [s for s in self.all_summaries if s.attended_days > 0]

    def _current_html(self) -> str:
        return build_payroll_html(self._filtered_summaries(), self.report, self.settings)

    def _refresh_preview(self) -> None:
        self.preview.updatePreview()

    def _on_paint_requested(self, printer: QPrinter) -> None:
        render_to_printer(self._current_html(), printer, do_print=True)

    def _on_print(self) -> None:
        dlg = QPrintDialog(self.printer, self)
        if dlg.exec() == QDialog.Accepted:
            render_to_printer(self._current_html(), self.printer, do_print=True)

    def _on_save_pdf(self) -> None:
        base_dir = os.path.dirname(self.report.file_path)
        default_name = os.path.join(base_dir, f"Maas_Dagitim_{self.report.month_key}.pdf")
        out_path, _ = QFileDialog.getSaveFileName(
            self,
            "Maaş Dağıtım Listesini PDF Olarak Kaydet",
            default_name,
            "PDF Dosyası (*.pdf)",
        )
        if not out_path:
            return
        pdf_printer = create_a4_printer(out_path)
        pages = render_to_printer(self._current_html(), pdf_printer, do_print=True)
        QMessageBox.information(
            self,
            "PDF Kaydedildi",
            f"Maaş dağıtım listesi kaydedildi ({pages} sayfa):\n{out_path}",
        )
