"""채팅 표시 영역: 사용자 말풍선, 스트리밍 답변, 도구 호출 위젯."""
from __future__ import annotations

import time

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ui.logo import StarburstLogo
from ui.markdown import markdown_to_rich_text
from ui.theme import COLOR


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
        self._layout.setSpacing(10)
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
            f"background: transparent; border: none; padding: 0; color: {COLOR['text']};"
            " font-size: 14px;"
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


class ToolCallWidget(QFrame):
    """도구 호출의 이름, 인자, 결과를 보여주는 접이식 카드."""

    def __init__(self, name: str, arguments: str = "", parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("toolCard")
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(12, 9, 12, 9)
        self._layout.setSpacing(8)

        header = QHBoxLayout()
        header.setContentsMargins(0, 0, 0, 0)
        header.setSpacing(8)

        icon = QLabel("⚙")
        icon.setStyleSheet(f"color: {COLOR['muted']}; font-size: 12px;")
        header.addWidget(icon)

        self._title_text = name or "이름 없음"
        title = QLabel(self._title_text)
        title.setStyleSheet(
            f"color: {COLOR['text']}; font-size: 12px; font-weight: 600;"
            " font-family: Consolas, 'Malgun Gothic', monospace;"
        )
        header.addWidget(title)

        self._status_label = QLabel()
        self._status_label.setStyleSheet(f"color: {COLOR['accent']}; font-size: 11px;")
        header.addWidget(self._status_label)
        header.addStretch(1)

        self._toggle_button = QToolButton()
        self._toggle_button.setText("▸")
        self._toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self._toggle_button.setToolTip("도구 호출 세부 정보")
        self._toggle_button.setStyleSheet(
            "QToolButton { border: none; background: transparent; padding: 0 3px;"
            f" color: {COLOR['muted']}; font-size: 12px; }}"
            "QToolButton:hover { background: transparent;"
            f" color: {COLOR['text_secondary']}; }}"
        )
        self._toggle_button.clicked.connect(self._toggle_details)
        header.addWidget(self._toggle_button)
        self._layout.addLayout(header)

        self._details = QWidget()
        details_layout = QVBoxLayout(self._details)
        details_layout.setContentsMargins(0, 0, 0, 0)
        details_layout.setSpacing(6)
        if arguments:
            args_label = QLabel(arguments)
            args_label.setWordWrap(True)
            args_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            args_label.setStyleSheet(
                "font-family: Consolas, monospace; font-size: 11px; "
                f"color: {COLOR['text_secondary']}; background-color: #F1EEE5; "
                "border-radius: 6px; padding: 6px 8px;"
            )
            details_layout.addWidget(args_label)

        self.result_edit = QTextEdit()
        self.result_edit.setObjectName("toolResult")
        self.result_edit.setReadOnly(True)
        self.result_edit.setFixedHeight(150)
        self.result_edit.setFont(_mono_font())
        details_layout.addWidget(self.result_edit)
        self._layout.addWidget(self._details)
        self._details.setVisible(False)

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
        self._status_label.setText(f"실행 중 · {self._format_duration(elapsed)}")

    def _stop_timer(self) -> float:
        self._timer.stop()
        return time.perf_counter() - self._started_at

    def _toggle_details(self) -> None:
        visible = not self._details.isVisible()
        self._details.setVisible(visible)
        self._toggle_button.setText("▾" if visible else "▸")

    def _open_details(self) -> None:
        self._details.setVisible(True)
        self._toggle_button.setText("▾")

    def set_result(self, result: str, is_error: bool = False, duration: float | None = None) -> None:
        elapsed = self._stop_timer()
        self.result_edit.setPlainText(result)
        seconds = duration if duration is not None else elapsed
        if is_error:
            self._status_label.setText(f"오류 · {self._format_duration(seconds)}")
            self._status_label.setStyleSheet(f"color: {COLOR['error']}; font-size: 11px;")
            self.result_edit.setStyleSheet(
                "QTextEdit { background-color: #FBEFEA; border: 1px solid #EBC7B9;"
                f" color: {COLOR['error']}; }}"
            )
            self._open_details()
        else:
            self._status_label.setText(f"완료 · {self._format_duration(seconds)}")
            self._status_label.setStyleSheet(f"color: {COLOR['muted']}; font-size: 11px;")

    def set_cancelled(
        self, message: str = "[중단됨] 사용자가 실행을 중단했습니다.", duration: float | None = None
    ) -> None:
        elapsed = self._stop_timer()
        self.result_edit.setPlainText(message)
        seconds = duration if duration is not None else elapsed
        self._status_label.setText(f"중단됨 · {self._format_duration(seconds)}")
        self._status_label.setStyleSheet(f"color: {COLOR['error']}; font-size: 11px;")
        self._open_details()


class ChatView(QScrollArea):
    """세션별 대화 표시 영역. 콘텐츠는 중앙 정렬된 단일 컬럼에 표시된다."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.viewport().setStyleSheet(f"background-color: {COLOR['bg']};")
        container = QWidget(self)
        container.setStyleSheet(f"background-color: {COLOR['bg']};")
        outer = QHBoxLayout(container)
        outer.setContentsMargins(24, 0, 24, 0)
        outer.setSpacing(0)
        outer.addStretch(1)
        self._column = QWidget()
        self._column.setMaximumWidth(780)
        outer.addWidget(self._column, 10)
        outer.addStretch(1)
        self._layout = QVBoxLayout(self._column)
        self._layout.setContentsMargins(0, 28, 0, 28)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._layout.setSpacing(18)
        self.setWidget(container)
        self._current: AssistantMessage | None = None
        self._welcome: QWidget | None = None
        self._follow_bottom = True
        self._build_welcome()
        self._install_scroll_tracking()

    def _build_welcome(self) -> None:
        welcome = QWidget()
        layout = QVBoxLayout(welcome)
        layout.setContentsMargins(0, 56, 0, 0)
        layout.setSpacing(14)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter)

        logo = StarburstLogo(60)
        layout.addWidget(logo, 0, Qt.AlignmentFlag.AlignHCenter)

        greeting = QLabel("무엇을 도와드릴까요?")
        greeting_font = QFont("Georgia")
        greeting_font.setStyleHint(QFont.StyleHint.Serif)
        greeting_font.setPixelSize(30)
        greeting.setFont(greeting_font)
        greeting.setStyleSheet(f"color: {COLOR['text']};")
        layout.addWidget(greeting, 0, Qt.AlignmentFlag.AlignHCenter)

        subtitle = QLabel("코드 작성, 디버깅, 파일 작업을 편하게 요청하세요.")
        subtitle.setStyleSheet(f"color: {COLOR['muted']}; font-size: 13px;")
        layout.addWidget(subtitle, 0, Qt.AlignmentFlag.AlignHCenter)

        self._layout.addWidget(welcome)
        self._welcome = welcome

    def _hide_welcome(self) -> None:
        if self._welcome is not None:
            self._layout.removeWidget(self._welcome)
            self._welcome.hide()
            self._welcome.setParent(None)
            self._welcome.deleteLater()
            self._welcome = None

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
        self._hide_welcome()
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
        self._hide_welcome()
        bubble = QWidget()
        row = QHBoxLayout(bubble)
        row.setContentsMargins(0, 0, 0, 0)
        row.addStretch(1)
        label = QLabel()
        label.setText(markdown_to_rich_text(text, variant="user"))
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setWordWrap(True)
        label.setMaximumWidth(620)
        label.setStyleSheet(
            f"background-color: {COLOR['user_bubble']}; color: {COLOR['text']}; "
            "border: none; border-radius: 16px; padding: 10px 16px;"
            " font-size: 14px;"
        )
        row.addWidget(label)
        self._layout.addWidget(bubble)
        self._scroll_to_bottom()

    def add_tool_widget(self, widget: QWidget) -> None:
        self._hide_welcome()
        if self._current is not None:
            self._current.add_tool(widget)
        else:
            self._layout.addWidget(widget)
        self._scroll_to_bottom()

    def remove_tool_widget(self, widget: QWidget | None) -> QWidget | None:
        """중단된 도구 호출 카드 하나를 화면에서 제거한다.

        같은 턴에서 이미 완료된 도구 카드와 텍스트는 그대로 남긴다. 카드를
        제거한 뒤 어시스턴트 컨테이너에 남은 내용이 없으면 컨테이너도 함께
        제거한다. 실제로 제거한 위젯(카드 또는 빈 컨테이너)을 반환한다.
        """
        if widget is None:
            return None
        owner = widget.parentWidget()
        owner_layout = owner.layout() if owner is not None else None
        if owner_layout is not None:
            owner_layout.removeWidget(widget)
        widget.hide()
        widget.setParent(None)
        widget.deleteLater()

        if not isinstance(owner, AssistantMessage):
            return widget
        if owner_layout is not None and owner_layout.count():
            return widget

        if owner is self._current:
            self._current = None
        container_owner = owner.parentWidget()
        container_layout = container_owner.layout() if container_owner is not None else None
        if container_layout is not None:
            container_layout.removeWidget(owner)
        owner.hide()
        owner.setParent(None)
        owner.deleteLater()
        return owner

    def clear(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.setParent(None)
                widget.deleteLater()
        self._current = None
        self._welcome = None
        self._build_welcome()
