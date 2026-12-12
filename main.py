"""CodingAgent GUI 애플리케이션 진입점."""

from __future__ import annotations

from PyQt6.QtWidgets import QApplication

from ui.main_window import MainWindow
from ui.theme import apply_theme


def main() -> None:
    app = QApplication.instance() or QApplication([])
    app.setApplicationName("CodingAgent")
    app.setOrganizationName("CodingAgent")
    apply_theme(app)
    window = MainWindow()
    window.show()
    raise SystemExit(app.exec())


if __name__ == "__main__":
    main()
