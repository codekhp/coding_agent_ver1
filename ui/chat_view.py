"""채팅 표시 영역: 사용자 말풍선, 스트리밍 답변, 도구 호출 위젯."""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QScrollArea,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from ui.markdown import markdown_to_rich_text


def _mono_font() -> QFont:
    font = QFont("Consolas")
    if font.family() == "Consolas":
        font.setStyleHint(QFont.StyleHint.Monospace)
    return font


class AssistantMessage(QWidget):
    """스트리밍되는 어시스턴트 답변을 표시하는 컨테이너."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(8)
        self._current_label: QLabel | None = None
        self._buffer = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(70)
        self._timer.timeout.connect(self._render_current)
        self._render_pending = False

    def _new_label(self) -> QLabel:
        label = QLabel()
        label.setWordWrap(True)
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse
            | Qt.TextInteractionFlag.LinksAccessibleByMouse
        )
        label.setOpenExternalLinks(True)
        label.setMinimumHeight(24)
        label.setStyleSheet(
            "background-color: #FFFFFF; border: 1px solid #C7D2FE; "
            "border-radius: 12px; padding: 12px 16px; color: #1E293B; "
            "font-size: 14px; line-height: 1.55;"
        )
        self._layout.addWidget(label)
        self._current_label = label
        self._buffer = ""
        return label

    def append(self, text: str) -> None:
        if not text:
            return
        if self._current_label is None:
            self._new_label()
        assert self._current_label is not None
        
        self._buffer += text
        self._render_pending = True
        if not self._timer.isActive():
            self._timer.start()

    def _render_current(self) -> None:
        if not self._render_pending or self._current_label is None:
            return
        try:
            self._current_label.setText(markdown_to_rich_text(self._buffer))
        finally:
            self._render_pending = False
        QTimer.singleShot(0, self._follow_chat_bottom)

    def _follow_chat_bottom(self) -> None:
        """부모 ChatView가 최하위 추종 중이면 레이아웃 갱신 후 따라간다."""
        parent = self.parent()
        while parent is not None:
            resync = getattr(parent, "_resync_follow_bottom", None)
            if callable(resync):
                resync()
                return
            parent = parent.parent()

    def flush(self) -> None:
        self._timer.stop()
        self._render_current()
        self._follow_chat_bottom()

    def finish(self) -> None:
        self.flush()
        self._current_label = None
        self._buffer = ""

    def add_tool(self, widget: QWidget) -> None:
        self.finish()
        self._layout.addWidget(widget)

    def set_empty_placeholder(self, text: str) -> None:
        if self._current_label is None:
            self._new_label()
            if self._current_label is not None:
                self._buffer = text
                self._current_label.setText(markdown_to_rich_text(text))


class ToolCallWidget(QWidget):
    """도구 호출의 이름, 인자, 결과를 보여주는 위젯."""

    def __init__(self, name: str, arguments: str = "", parent=None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)

        self._title_text = f"도구 호출 · {name or '이름 없음'}"
        title = QLabel(self._title_text)
        title.setWordWrap(True)
        title.setStyleSheet("font-size: 13px; font-weight: 700; color: #4338CA;")
        self._title_label = title
        self._layout.addWidget(title)

        if arguments:
            args_label = QLabel(arguments)
            args_label.setWordWrap(True)
            args_label.setStyleSheet(
                "font-family: Consolas, monospace; font-size: 11px; "
                "background-color: #EEF2FF; color: #3730A3; "
                "border-radius: 6px; padding: 6px 8px;"
            )
            self._layout.addWidget(args_label)

        self.result_edit = QTextEdit()
        self.result_edit.setReadOnly(True)
        self.result_edit.setFixedHeight(150)
        self.result_edit.setFont(_mono_font())
        self.result_edit.setStyleSheet(
            "QTextEdit { background-color: #F8FAFF; border: 1px solid #C7D2FE; color: #1E293B; }"
        )
        self._layout.addWidget(self.result_edit)

        self._started_at = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._tick_running)
        self._timer.start()
        self._tick_running()

    @staticmethod
    def _format_duration(duration: float) -> str:
        if duration < 1:
            return f"{duration:.2f}초"
        if duration < 60:
            return f"{duration:.1f}초"
        return f"{int(duration // 60)}분 {duration % 60:.0f}초"

    def _tick_running(self) -> None:
        elapsed = time.perf_counter() - self._started_at
        self._title_label.setText(f"{self._title_text} · 실행 중 {self._format_duration(elapsed)}")

    def _stop_timer(self) -> float:
        self._timer.stop()
        return time.perf_counter() - self._started_at

    def _set_duration(self, duration: float | None) -> None:
        if duration is None:
            return
        self._title_label.setText(f"{self._title_text} · {self._format_duration(duration)}")

    def set_result(self, result: str, is_error: bool = False, duration: float | None = None) -> None:
        elapsed = self._stop_timer()
        self.result_edit.setPlainText(result)
        self._set_duration(duration if duration is not None else elapsed)
        if is_error:
            self.result_edit.setStyleSheet(
                "QTextEdit { background-color: #FFF1F2; border: 1px solid #FDA4AF; color: #881337; }"
            )

    def set_cancelled(self, message: str = "[중단됨] 사용자가 실행을 중단했습니다.", duration: float | None = None) -> None:
        elapsed = self._stop_timer()
        self.result_edit.setPlainText(message)
        self._set_duration(duration if duration is not None else elapsed)
        self.result_edit.setStyleSheet(
            "QTextEdit { background-color: #FFFBEB; border: 1px solid #FCD34D; color: #92400E; }"
        )


class ChatView(QScrollArea):
    """세션별 대화 표시 영역."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        container = QWidget(self)
        container.setStyleSheet("background-color: #F4F6FB;")
        self._layout = QVBoxLayout(container)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._layout.setSpacing(12)
        self.setWidget(container)
        self._current: AssistantMessage | None = None
        self._follow_bottom = True
        self._install_scroll_tracking()

    def _scroll_to_bottom(self) -> None:
        if not self._follow_bottom:
            return
        self._scroll_to_bottom_now()
        # 레이아웃이 뒤늦게 갱신될 수 있어 한 번 더 보정한다.
        QTimer.singleShot(0, self._scroll_to_bottom_now)

    def _scroll_to_bottom_now(self) -> None:
        if not self._follow_bottom:
            return
        bar = self.verticalScrollBar()
        if bar is not None:
            bar.setValue(bar.maximum())

    def _is_at_bottom(self) -> bool:
        bar = self.verticalScrollBar()
        if bar is None:
            return True
        return bar.value() >= bar.maximum() - 1

    def _on_scroll_value_changed(self, value: int) -> None:
        self._follow_bottom = self._is_at_bottom()

    def _on_range_changed(self, _minimum: int, maximum: int) -> None:
        """스트리밍으로 내용이 커져 범위가 늘면 최하위를 따라간다."""
        if not self._follow_bottom:
            return
        bar = self.verticalScrollBar()
        if bar is not None and bar.value() < maximum:
            bar.setValue(maximum)

    def _install_scroll_tracking(self) -> None:
        bar = self.verticalScrollBar()
        if bar is None:
            return
        bar.valueChanged.connect(self._on_scroll_value_changed)
        bar.rangeChanged.connect(self._on_range_changed)
        self._follow_bottom = self._is_at_bottom()

    def _resync_follow_bottom(self) -> None:
        """레이아웃 변경 후, 사용자가 최하위에 있으면 추적을 재개한다."""
        if self._follow_bottom:
            self._scroll_to_bottom()

    # ------------------------------------------------------------- public API

    def ensure_assistant(self) -> AssistantMessage:
        if self._current is None:
            self._current = AssistantMessage(self)
            self._layout.addWidget(self._current)
            self._scroll_to_bottom()
        return self._current

    def reset_assistant(self) -> None:
        """현재 스트리밍 컨테이너를 끝내고 다음 턴용 새 컨테이너를 준비합니다."""
        if self._current is not None:
            self._current.flush()
        self._current = None

    def append_user(self, text: str) -> None:
        bubble = QWidget()
        row = QHBoxLayout(bubble)
        row.setContentsMargins(0, 0, 0, 0)
        label = QLabel()
        label.setText(markdown_to_rich_text(text, variant="user"))
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(True)
        label.setStyleSheet(
            "background-color: #E0E7FF; color: #312E81; "
            "border: 1px solid #818CF8; border-radius: 14px; padding: 10px 14px;"
        )
        row.addWidget(label)
        self._layout.addWidget(bubble)
        self._scroll_to_bottom()

    def add_tool_widget(self, widget: QWidget) -> None:
        if self._current is not None:
            self._current.add_tool(widget)
        else:
            self._layout.addWidget(widget)
        self._scroll_to_bottom()

    def remove_tool_widget(self, widget: QWidget | None) -> QWidget | None:
        """도구 호출이 담긴 어시스턴트 채팅 전체를 화면에서 제거한다.

        위젯이 속한 AssistantMessage 컨테이너(텍스트+도구들)를 통째로 지운다.
        위젯이 없으면 현재 스트리밍 컨테이너를 제거한다. 제거한 위젯을 반환한다.
        """
        target: QWidget | None = widget
        if target is not None and isinstance(target.parent(), AssistantMessage):
            target = target.parent()
        if target is None:
            target = self._current
        if target is None:
            return None
        if target is self._current:
            self._current = None
        owner = target.parentWidget()
        layout = owner.layout() if owner is not None else None
        if layout is not None:
            layout.removeWidget(target)
        target.deleteLater()
        return target

    def clear(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._current = None
