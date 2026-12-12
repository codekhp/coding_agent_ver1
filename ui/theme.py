"""Claude Desktop 풍의 웜 톤 테마.

크림색 배경(#F5F4EE)과 테라코타 포인트(#D97757)를 사용하는
전역 스타일시트와 색상 팔레트를 제공한다.
"""

from __future__ import annotations

from string import Template

from PyQt6.QtGui import QColor, QFont, QPalette
from PyQt6.QtWidgets import QApplication

COLOR = {
    "bg": "#F5F4EE",
    "sidebar": "#EFEDE4",
    "hover": "#E9E6DA",
    "selected": "#E2DED0",
    "border": "#DCD8CB",
    "border_soft": "#E7E3D7",
    "text": "#1F1E1D",
    "text_secondary": "#5E5B52",
    "muted": "#8D897C",
    "placeholder": "#9A9588",
    "accent": "#D97757",
    "accent_hover": "#C96744",
    "accent_pressed": "#B95E3E",
    "accent_disabled": "#E7C9BC",
    "input": "#FFFFFF",
    "tool_bg": "#FBFAF6",
    "user_bubble": "#E9E5D9",
    "error": "#B3402A",
    "error_bg": "#F7E7E0",
    "ok": "#6E8B5B",
}

_QSS = Template(
    """
QMainWindow, QDialog {
    background-color: $bg;
}
QWidget {
    color: $text;
}
QLabel {
    background: transparent;
}

QPushButton {
    background-color: transparent;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 6px 12px;
    color: $text_secondary;
}
QPushButton:hover {
    background-color: $hover;
}
QPushButton:pressed {
    background-color: $selected;
}
QPushButton:disabled {
    color: #B8B3A6;
    border-color: #ECE8DC;
    background-color: transparent;
}
QPushButton[variant="primary"] {
    background-color: $accent;
    color: #FFFFFF;
    border: none;
    font-weight: 600;
}
QPushButton[variant="primary"]:hover {
    background-color: $accent_hover;
}
QPushButton[variant="primary"]:pressed {
    background-color: $accent_pressed;
}
QPushButton[variant="primary"]:disabled {
    background-color: $accent_disabled;
    color: #FBF5F1;
}
QPushButton[variant="danger"]:hover {
    background-color: $error_bg;
    color: $error;
}

QToolButton {
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    padding: 4px 8px;
    color: $text_secondary;
}
QToolButton:hover {
    background-color: $hover;
}
QToolButton:pressed {
    background-color: $selected;
}
QToolButton:disabled {
    color: #B8B3A6;
    background-color: transparent;
}

QLineEdit, QPlainTextEdit, QTextEdit, QComboBox, QSpinBox {
    background-color: $input;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: $accent;
    selection-color: #FFFFFF;
}
QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus {
    border: 1px solid $accent;
}
QLineEdit:disabled, QPlainTextEdit:disabled, QTextEdit:disabled {
    color: #B8B3A6;
}

QComboBox {
    padding: 4px 8px;
    background-color: transparent;
    border: 1px solid transparent;
    color: $text_secondary;
}
QComboBox:hover {
    background-color: $hover;
}
QComboBox::drop-down {
    border: none;
    width: 18px;
}
QComboBox QAbstractItemView {
    background-color: $input;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 4px;
    outline: 0;
    selection-background-color: $hover;
    selection-color: $text;
}
QDialog QComboBox {
    background-color: $input;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 4px 10px;
}
QDialog QListWidget {
    background-color: $input;
    border: 1px solid $border;
    border-radius: 10px;
    padding: 4px;
}

QListWidget {
    background-color: transparent;
    border: none;
    outline: 0;
    color: $text_secondary;
}
QListWidget::item {
    padding: 7px 10px;
    margin: 1px 0;
    border-radius: 8px;
}
QListWidget::item:hover {
    background-color: $hover;
}
QListWidget::item:selected {
    background-color: $selected;
    color: $text;
}

QScrollArea {
    border: none;
    background: transparent;
}
QScrollBar:vertical {
    background: transparent;
    width: 10px;
    margin: 2px;
}
QScrollBar::handle:vertical {
    background: #D3CFC2;
    min-height: 32px;
    border-radius: 3px;
}
QScrollBar::handle:vertical:hover {
    background: #C2BDAD;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: transparent;
}
QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 2px;
}
QScrollBar::handle:horizontal {
    background: #D3CFC2;
    min-width: 32px;
    border-radius: 3px;
}
QScrollBar::handle:horizontal:hover {
    background: #C2BDAD;
}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {
    width: 0;
}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {
    background: transparent;
}

QMenu {
    background-color: $input;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 4px;
}
QMenu::item {
    padding: 6px 24px 6px 12px;
    border-radius: 6px;
    background: transparent;
}
QMenu::item:selected {
    background-color: $hover;
}
QMenu::separator {
    height: 1px;
    background-color: $border_soft;
    margin: 4px 8px;
}

QToolTip {
    background-color: #30302C;
    color: #F5F4EE;
    border: none;
    padding: 5px 8px;
}

QCheckBox {
    spacing: 8px;
}
QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid #C6C1B3;
    border-radius: 4px;
    background-color: $input;
}
QCheckBox::indicator:hover {
    border-color: $accent;
}
QCheckBox::indicator:checked {
    background-color: $accent;
    border-color: $accent;
}

QSpinBox::up-button, QSpinBox::down-button {
    width: 16px;
    background: transparent;
    border: none;
}

QDialogButtonBox QPushButton {
    min-width: 72px;
}

QFrame#composer {
    background-color: $input;
    border: 1px solid $border;
    border-radius: 22px;
}
QPlainTextEdit#promptEdit {
    background: transparent;
    border: none;
    padding: 4px 6px;
    color: $text;
    font-size: 14px;
}
QFrame#toolCard {
    background-color: $tool_bg;
    border: 1px solid #E5E1D5;
    border-radius: 12px;
}
QTextEdit#toolResult {
    background-color: #F4F2EA;
    border: 1px solid #E5E1D5;
    border-radius: 8px;
    padding: 6px;
    color: $text_secondary;
    font-family: Consolas, monospace;
    font-size: 12px;
}
QPlainTextEdit#commandEditor {
    background-color: #262624;
    color: #EDEAE2;
    border: 1px solid #3A3934;
    border-radius: 10px;
    padding: 10px;
    font-family: Consolas, monospace;
    font-size: 12px;
    selection-background-color: $accent;
}
"""
).safe_substitute(COLOR)

STYLESHEET = _QSS


def _build_palette() -> QPalette:
    palette = QPalette()
    palette.setColor(QPalette.ColorRole.Window, QColor(COLOR["bg"]))
    palette.setColor(QPalette.ColorRole.WindowText, QColor(COLOR["text"]))
    palette.setColor(QPalette.ColorRole.Base, QColor(COLOR["input"]))
    palette.setColor(QPalette.ColorRole.AlternateBase, QColor(COLOR["tool_bg"]))
    palette.setColor(QPalette.ColorRole.Text, QColor(COLOR["text"]))
    palette.setColor(QPalette.ColorRole.PlaceholderText, QColor(COLOR["placeholder"]))
    palette.setColor(QPalette.ColorRole.Button, QColor(COLOR["bg"]))
    palette.setColor(QPalette.ColorRole.ButtonText, QColor(COLOR["text_secondary"]))
    palette.setColor(QPalette.ColorRole.Highlight, QColor(COLOR["accent"]))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.ColorRole.ToolTipBase, QColor("#30302C"))
    palette.setColor(QPalette.ColorRole.ToolTipText, QColor("#F5F4EE"))
    for role in (
        QPalette.ColorRole.WindowText,
        QPalette.ColorRole.Text,
        QPalette.ColorRole.ButtonText,
    ):
        palette.setColor(QPalette.ColorGroup.Disabled, role, QColor("#B8B3A6"))
    return palette


def apply_theme(app: QApplication) -> None:
    app.setStyle("Fusion")
    font = QFont("Segoe UI", 10)
    app.setFont(font)
    app.setPalette(_build_palette())
    app.setStyleSheet(STYLESHEET)
