from __future__ import annotations

import os
import sys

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
    app_dir = os.path.dirname(os.path.abspath(__file__))
    app = QApplication(sys.argv)
    app.setApplicationName("Personel Giriş Çıkış & Maaş Takip")

    initial_excel = _find_default_excel(app_dir)
    win = MainWindow(app_dir=app_dir, initial_excel=initial_excel)
    win.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
