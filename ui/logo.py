"""Claude의 태양(스타버스트) 로고를 닮은 장식 위젯."""
from __future__ import annotations

import math

from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from ui.theme import COLOR

_RAY_LENGTHS = (0.46, 0.35, 0.45, 0.37, 0.46, 0.33, 0.45, 0.37, 0.46, 0.34, 0.45, 0.38)


class StarburstLogo(QWidget):
    """12개의 둥근 광선으로 이루어진 스타버스트 로고."""

    def __init__(self, size: int = 28, color: str | None = None, parent=None) -> None:
        super().__init__(parent)
        self._color = QColor(color or COLOR["accent"])
        self.setFixedSize(size, size)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)

    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        side = float(min(self.width(), self.height()))
        painter.translate(side / 2.0, side / 2.0)
        pen = QPen(
            self._color,
            max(1.4, side * 0.085),
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
        )
        painter.setPen(pen)
        inner = side * 0.055
        for index, length in enumerate(_RAY_LENGTHS):
            painter.save()
            painter.rotate(index * (360.0 / len(_RAY_LENGTHS)) + math.sin(index) * 1.5)
            painter.drawLine(QPointF(inner, 0.0), QPointF(side * length, 0.0))
            painter.restore()
        painter.end()
