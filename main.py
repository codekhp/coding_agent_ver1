"""CodingAgent GUI 애플리케이션 진입점."""

from __future__ import annotations

import sys

from PyQt6.QtWidgets import QApplication

from ui.logo import logo_icon
from ui.main_window import MainWindow
from ui.theme import apply_theme


def _set_windows_app_id() -> None:
    """작업표시줄이 python.exe 대신 앱 아이콘으로 그룹화되게 한다."""
    if sys.platform != "win32":
        return
    try:
        import ctypes

        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            "Codekhp.CodingAgent"
        )
    except Exception:
        pass


def main() -> None:
    _set_windows_app_id()
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("CodingAgent")
    app.setOrganizationName("CodingAgent")
    app.setWindowIcon(logo_icon())
    apply_theme(app)
    window = MainWindow()
    window.show()
    raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
