"""사이드바: 세션 목록, 스킬 목록, MCP 서버 상태 (Claude Desktop 스타일)."""
from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ui.logo import LogoMark
from ui.theme import COLOR

if TYPE_CHECKING:
    from agent.mcp.manager import MCPServerState
    from agent.sessions.store import SessionSummary
    from agent.skills import Skill

_STATE_COLORS = {
    "ready": COLOR["ok"],
    "starting": COLOR["accent"],
    "error": COLOR["error"],
    "stopped": COLOR["muted"],
    "disabled": COLOR["muted"],
}


class Sidebar(QWidget):
    sessionSelected = pyqtSignal(str)
    newSessionRequested = pyqtSignal()
    skillSelected = pyqtSignal(str)
    renameRequested = pyqtSignal()
    deleteRequested = pyqtSignal()
    mcpConnectionRequested = pyqtSignal(str, bool)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedWidth(272)
        self.setStyleSheet(f"Sidebar {{ background-color: {COLOR['sidebar']}; }}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 16, 12, 12)
        layout.setSpacing(10)

        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(6, 0, 0, 2)
        brand_row.setSpacing(8)
        brand_row.addWidget(LogoMark(24))
        brand = QLabel("Coding Agent")
        brand_font = QFont("Georgia")
        brand_font.setStyleHint(QFont.StyleHint.Serif)
        brand_font.setPixelSize(17)
        brand_font.setWeight(QFont.Weight.DemiBold)
        brand.setFont(brand_font)
        brand.setStyleSheet(f"color: {COLOR['text']};")
        brand_row.addWidget(brand)
        brand_row.addStretch(1)
        layout.addLayout(brand_row)

        self.new_button = QPushButton("＋   새 대화")
        self.new_button.setProperty("variant", "primary")
        self.new_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.new_button.setFixedHeight(38)
        self.new_button.setStyleSheet("font-size: 13px; font-weight: 600;")
        self.new_button.clicked.connect(lambda: self.newSessionRequested.emit())
        layout.addWidget(self.new_button)

        self.session_label = self._section_label("대화")
        layout.addWidget(self.session_label)
        self.session_list = QListWidget()
        self.session_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.session_list.customContextMenuRequested.connect(self._show_session_menu)
        self.session_list.currentRowChanged.connect(self._on_session_row)
        self.session_list.itemDoubleClicked.connect(lambda _item: self.renameRequested.emit())
        layout.addWidget(self.session_list, 1)

        layout.addWidget(self._divider())
        self.skill_label = self._section_label("스킬")
        layout.addWidget(self.skill_label)
        self.skill_list = QListWidget()
        self.skill_list.setFixedHeight(132)
        self.skill_list.itemDoubleClicked.connect(self._on_skill_double_clicked)
        layout.addWidget(self.skill_list)

        layout.addWidget(self._divider())
        self.mcp_label = self._section_label("MCP 서버")
        layout.addWidget(self.mcp_label)
        self.mcp_list = QListWidget()
        self.mcp_list.setFixedHeight(132)
        self.mcp_list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.mcp_list.customContextMenuRequested.connect(self._show_mcp_menu)
        layout.addWidget(self.mcp_list)

        self._busy = False
        self._current_session: str | None = None
        self._mcp_states: dict[str, "MCPServerState"] = {}
        self._suppress_selection = False

    @staticmethod
    def _section_label(text: str) -> QLabel:
        label = QLabel(text)
        label.setStyleSheet(
            f"color: {COLOR['muted']}; font-size: 11px; font-weight: 600;"
            " padding-left: 6px; letter-spacing: 1px;"
        )
        return label

    @staticmethod
    def _divider() -> QFrame:
        divider = QFrame()
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background-color: {COLOR['border_soft']}; border: none;")
        return divider

    def _show_session_menu(self, pos: QPoint) -> None:
        item = self.session_list.itemAt(pos)
        if item is None:
            return
        self.session_list.setCurrentItem(item)
        menu = QMenu(self)
        rename_action = QAction("이름 변경", menu)
        delete_action = QAction("삭제", menu)
        rename_action.triggered.connect(lambda: self.renameRequested.emit())
        delete_action.triggered.connect(lambda: self.deleteRequested.emit())
        menu.addAction(rename_action)
        menu.addAction(delete_action)
        menu.exec(self.session_list.mapToGlobal(pos))

    def _on_session_row(self, row: int) -> None:
        if row < 0:
            self._current_session = None
            return
        item = self.session_list.item(row)
        if item is not None:
            self._current_session = item.data(Qt.ItemDataRole.UserRole)
            if not self._suppress_selection:
                self.sessionSelected.emit(str(self._current_session))

    def _on_skill_double_clicked(self, item) -> None:
        name = str(item.data(Qt.ItemDataRole.UserRole))
        if name:
            self.skillSelected.emit(name)

    def set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.new_button.setEnabled(not busy)
        self.session_list.setEnabled(not busy)
        self.skill_list.setEnabled(not busy)

    def set_sessions(self, sessions: list["SessionSummary"]) -> None:
        current = self._current_session
        self._suppress_selection = True
        try:
            self.session_list.blockSignals(True)
            self.session_list.clear()
            for session in sessions:
                item = QListWidgetItem(session.title or "새 대화")
                item.setData(Qt.ItemDataRole.UserRole, session.id)
                item.setSizeHint(QSize(0, 34))
                workspace = session.workspace or "작업공간 미지정"
                item.setToolTip(
                    f"{workspace}\n{session.message_count}개 메시지 · {session.updated_at}"
                )
                self.session_list.addItem(item)
                if session.id == current:
                    self.session_list.setCurrentItem(item)
            self.session_list.blockSignals(False)
            self._on_session_row(self.session_list.currentRow())
        finally:
            self._suppress_selection = False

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

    def selected_session_id(self) -> str | None:
        item = self.session_list.currentItem()
        if item is None:
            return None
        return str(item.data(Qt.ItemDataRole.UserRole))

    def set_skills(self, skills: list["Skill"]) -> None:
        self.skill_list.clear()
        if not skills:
            placeholder = QListWidgetItem("스킬 없음")
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            placeholder.setForeground(QColor(COLOR["placeholder"]))
            self.skill_list.addItem(placeholder)
            return
        for skill in skills:
            item = QListWidgetItem(f"◆  {skill.name}")
            item.setData(Qt.ItemDataRole.UserRole, skill.name)
            item.setSizeHint(QSize(0, 30))
            item.setToolTip(skill.description)
            item.setWhatsThis(skill.description)
            self.skill_list.addItem(item)

    def set_mcp_servers(self, states: list["MCPServerState"]) -> None:
        self.mcp_list.clear()
        self._mcp_states = {state.name: state for state in states}
        if not states:
            placeholder = QListWidgetItem("설정된 MCP 서버 없음")
            placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
            placeholder.setForeground(QColor(COLOR["placeholder"]))
            self.mcp_list.addItem(placeholder)
            return
        for state in states:
            connected = bool(getattr(state, "connected", True))
            if not connected:
                status = "연결 안 됨"
            elif state.state == "ready":
                status = "연결됨"
            elif state.state == "starting":
                status = "연결 중"
            elif state.state == "error":
                status = "연결 실패"
            else:
                status = "연결 안 됨"
            text = f"●  {state.name}"
            item = QListWidgetItem(text)
            color = _STATE_COLORS.get(state.state, COLOR["muted"]) if connected else COLOR["muted"]
            item.setForeground(QColor(color))
            item.setSizeHint(QSize(0, 30))
            tool_names = ", ".join(
                str(t.get("name")) for t in state.tools if isinstance(t, dict) and t.get("name")
            )
            tooltip = f"상태: {status}"
            if state.tool_count:
                tooltip += f"\n도구 {state.tool_count}개"
            if tool_names:
                tooltip += f"\n{tool_names}"
            if state.error:
                tooltip += f"\n오류: {state.error}"
            if connected:
                action_label = "다시 연결 · 연결 끊기" if state.state == "error" else "연결 끊기"
            else:
                action_label = "연결"
            tooltip += f"\n\n우클릭: {action_label}"
            item.setToolTip(tooltip)
            item.setData(Qt.ItemDataRole.UserRole, state.name)
            self.mcp_list.addItem(item)

    def _show_mcp_menu(self, pos: QPoint) -> None:
        item = self.mcp_list.itemAt(pos)
        if item is None:
            return
        name = str(item.data(Qt.ItemDataRole.UserRole) or "")
        state = self._mcp_states.get(name)
        if not name or state is None:
            return
        connected = bool(getattr(state, "connected", True))
        menu = QMenu(self)
        if connected and state.state == "error":
            actions = [("다시 연결", True), ("연결 끊기", False)]
        elif connected:
            actions = [("연결 끊기", False)]
        else:
            actions = [("연결", True)]
        for label, desired in actions:
            action = QAction(label, menu)
            action.setEnabled(not self._busy)
            action.triggered.connect(
                lambda _checked=False, server=name, value=desired: self.mcpConnectionRequested.emit(server, value)
            )
            menu.addAction(action)
        menu.exec(self.mcp_list.mapToGlobal(pos))
