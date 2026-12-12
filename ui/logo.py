"""앱 로고 마크 위젯과 아이콘."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QIcon, QPainter, QPixmap
from PyQt6.QtWidgets import QWidget

_MARK_PATH = Path(__file__).resolve().parent / "assets" / "logo.png"
_ICON_PATH = Path(__file__).resolve().parent / "assets" / "app_icon.png"


def logo_pixmap() -> QPixmap:
    return QPixmap(str(_MARK_PATH))


def logo_icon() -> QIcon:
    """타이틀바·작업표시줄용 멀티 해상도 아이콘."""
    icon = QIcon()
    source = QPixmap(str(_ICON_PATH))
    if source.isNull():
        source = logo_pixmap()
    if source.isNull():
        return icon
    for size in (16, 24, 32, 48, 64, 128, 256):
        icon.addPixmap(
            source.scaled(
                size,
                size,
                Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
        )
    return icon


class LogoMark(QWidget):
    """둥근 타일 형태의 앱 로고."""

    def __init__(self, size: int = 28, parent=None) -> None:
        super().__init__(parent)
        self._pixmap = logo_pixmap()
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        if self._pixmap.isNull():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        side = float(min(self.width(), self.height()))
        painter.drawPixmap(
            QRectF(0.0, 0.0, side, side),
            self._pixmap,
            QRectF(self._pixmap.rect()),
        )
        painter.end()
