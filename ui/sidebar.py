"""사이드바: 세션 목록, 스킬 목록, MCP 서버 상태."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

if TYPE_CHECKING:
    from agent.mcp.manager import MCPServerState
    from agent.sessions.store import Session
    from agent.skills import Skill


class Sidebar(QWidget):
    sessionSelected = pyqtSignal(str)
    newSessionRequested = pyqtSignal()
    skillSelected = pyqtSignal(str)
    renameRequested = pyqtSignal()
    deleteRequested = pyqtSignal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedWidth(264)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        title = QLabel("Coding Agent")
        title.setStyleSheet("font-size: 15px; font-weight: 600; color: #2F3542;")
        layout.addWidget(title)

        actions = QHBoxLayout()
        self.new_button = QPushButton("새 대화")
        self.new_button.clicked.connect(lambda: self.newSessionRequested.emit())
        self.rename_button = QPushButton("이름 변경")
        self.rename_button.clicked.connect(lambda: self.renameRequested.emit())
        self.delete_button = QPushButton("삭제")
        self.delete_button.clicked.connect(lambda: self.deleteRequested.emit())
        actions.addWidget(self.new_button)
        actions.addWidget(self.rename_button)
        actions.addWidget(self.delete_button)
        layout.addLayout(actions)

        self.session_label = QLabel("세션")
        self.session_label.setStyleSheet("font-size: 11px; font-weight: 600; color: #6B7280; padding-top: 6px;")
        layout.addWidget(self.session_label)
        self.session_list = QListWidget()
        self.session_list.currentRowChanged.connect(self._on_session_row)
        layout.addWidget(self.session_list)

        divider = QFrame()
        divider.setFrameShape(QFrame.Shape.HLine)
        divider.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(divider)

        self.skill_label = QLabel("스킬")
        self.skill_label.setStyleSheet("font-size: 11px; font-weight: 600; color: #6B7280; padding-top: 6px;")
        layout.addWidget(self.skill_label)
        self.skill_list = QListWidget()
        self.skill_list.itemDoubleClicked.connect(self._on_skill_double_clicked)
        layout.addWidget(self.skill_list)

        divider2 = QFrame()
        divider2.setFrameShape(QFrame.Shape.HLine)
        divider2.setFrameShadow(QFrame.Shadow.Sunken)
        layout.addWidget(divider2)

        self.mcp_label = QLabel("MCP 서버")
        self.mcp_label.setStyleSheet("font-size: 11px; font-weight: 600; color: #6B7280; padding-top: 6px;")
        layout.addWidget(self.mcp_label)
        self.mcp_list = QListWidget()
        layout.addWidget(self.mcp_list)

        self._busy = False
        self._current_session: str | None = None
        self._suppress_selection = False
        self._update_buttons()

    def _on_session_row(self, row: int) -> None:
        if row < 0:
            self._current_session = None
            self._update_buttons()
            return
        item = self.session_list.item(row)
        if item is not None:
            self._current_session = str(item.data(Qt.ItemDataRole.UserRole))
            if not self._suppress_selection:
                self.sessionSelected.emit(self._current_session)
        self._update_buttons()

    def _on_skill_double_clicked(self, item) -> None:
        name = str(item.data(Qt.ItemDataRole.UserRole))
        if name:
            self.skillSelected.emit(name)

    def _update_buttons(self) -> None:
        enabled = not self._busy and self._current_session is not None
        self.rename_button.setEnabled(enabled)
        self.delete_button.setEnabled(enabled)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.new_button.setEnabled(not busy)
        self.session_list.setEnabled(not busy)
        self.skill_list.setEnabled(not busy)
        self._update_buttons()

    def set_sessions(self, sessions: list["Session"]) -> None:
        current = self._current_session
        self._suppress_selection = True
        try:
            self.session_list.blockSignals(True)
            self.session_list.clear()
            for session in sessions:
                item = QListWidgetItem(session.title or "새 대화")
                item.setData(Qt.ItemDataRole.UserRole, session.id)
                item.setToolTip(f"{len(session.messages)}개 메시지 · {session.updated_at}")
                self.session_list.addItem(item)
                if session.id == current:
                    self.session_list.setCurrentItem(item)
            self.session_list.blockSignals(False)
            self._on_session_row(self.session_list.currentRow())
        finally:
            self._suppress_selection = False
        self._update_buttons()

    def select_session(self, session_id: str) -> None:
        self._suppress_selection = True
        try:
            for row in range(self.session_list.count()):
                item = self.session_list.item(row)
                if item is not None and str(item.data(Qt.ItemDataRole.UserRole)) == session_id:
                    self.session_list.setCurrentRow(row)
                    self._on_session_row(row)
                    break
        finally:
            self._suppress_selection = False
        self._update_buttons()

    def selected_session_id(self) -> str | None:
        item = self.session_list.currentItem()
        if item is None:
            return None
        return str(item.data(Qt.ItemDataRole.UserRole))

    def set_skills(self, skills: list["Skill"]) -> None:
        self.skill_list.clear()
        for skill in skills:
            item = QListWidgetItem(skill.name)
            item.setData(Qt.ItemDataRole.UserRole, skill.name)
            item.setToolTip(skill.description)
            item.setWhatsThis(skill.description)
            self.skill_list.addItem(item)

    def set_mcp_servers(self, states: list["MCPServerState"]) -> None:
        self.mcp_list.clear()
        if not states:
            self.mcp_list.addItem("설정된 MCP 서버 없음")
            return
        for state in states:
            text = f"{state.name} — {state.state}"
            if state.tool_count:
                text += f" ({state.tool_count}개 도구)"
            if state.error:
                text += " ⚠"
            item = QListWidgetItem(text)
            tool_names = ", ".join(
                str(t.get("name")) for t in state.tools if isinstance(t, dict) and t.get("name")
            )
            tooltip = state.error or state.description
            if tool_names:
                tooltip = (tooltip + "\n" if tooltip else "") + f"도구: {tool_names}"
            item.setToolTip(tooltip)
            item.setData(Qt.ItemDataRole.UserRole, state.name)
            self.mcp_list.addItem(item)
