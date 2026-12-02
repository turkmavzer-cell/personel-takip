from __future__ import annotations

import ctypes
import os
import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from ui_main import MainWindow


def _find_default_excel(app_dir: str) -> str:
    parent_dir = os.path.dirname(app_dir)
    preferred = os.path.join(parent_dir, "1_StandardReport.xls")
    if os.path.exists(preferred):
        return preferred
    try:
        for name in sorted(os.listdir(parent_dir)):
            if name.lower().endswith((".xls", ".xlsx", ".xlsm")):
                return os.path.join(parent_dir, name)
    except OSError:
        pass
    return ""


def main() -> int:
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("PersonelTakip.App.1")
        except Exception:
            pass

    app_dir = os.path.dirname(os.path.abspath(__file__))
    app = QApplication(sys.argv)
    app.setApplicationName("Personel Giriş Çıkış & Maaş Takip")

    icon_path = os.path.join(app_dir, "app_icon.ico")
    app_icon = QIcon(icon_path) if os.path.exists(icon_path) else QIcon()
    if not app_icon.isNull():
        app.setWindowIcon(app_icon)

    initial_excel = _find_default_excel(app_dir)
    win = MainWindow(app_dir=app_dir, initial_excel=initial_excel)
    if not app_icon.isNull():
        win.setWindowIcon(app_icon)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
