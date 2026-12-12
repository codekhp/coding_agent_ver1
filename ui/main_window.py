"""CodingAgent의 메인 윈도우.

채팅 UI, 세션 저장소, 도구 레지스트리, 승인 게이트, 워커 스레드를 하나의
애플리케이션 흐름으로 연결한다. AgentRunner는 워커 스레드에서 실행하고,
그 시그널은 Qt의 자동 큐 연결을 통해 이 윈도우(UI 스레드)에서 처리한다.
"""

from __future__ import annotations

import threading
from pathlib import Path

from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal, pyqtSlot
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QInputDialog,
    QPlainTextEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from agent.approvals import ApprovalRequest, ApprovalService
from agent.config import Config
from agent.llm import LLMError, OpenAICompatibleClient
from agent.agent.runner import AgentRunner
from agent.mcp.manager import MCPManager
from agent.models import Message
from agent.prompts import build_system_prompt
from agent.sessions.store import Session, SessionStore
from agent.skills import Skill, load_skills
from agent.tools.filesystem import create_filesystem_tools
from agent.tools.registry import Tool, ToolRegistry
from agent.tools.shell import ShellTool
from agent.tools.mcp_servers import create_add_mcp_server_tool
from agent.tools.skills import create_load_skill_tool, create_skill_creator_tool
from ui.approval_dialog import ApprovalDialog
from ui.chat_view import AssistantMessage, ChatView, ToolCallWidget
from ui.logo import logo_icon
from ui.mcp_dialog import MCPDialog
from ui.settings_dialog import SettingsDialog
from ui.sidebar import Sidebar
from ui.theme import COLOR


class MainWindow(QMainWindow):
    approvalRequested = pyqtSignal(str, str, str)
    mcpReady = pyqtSignal()

    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Coding Agent")
        self.setWindowIcon(logo_icon())
        self.resize(1200, 800)

        self.config = Config.load()
        self.app_root = Path(__file__).resolve().parents[1]
        self.workspace = Path(self.config.workspace or self.app_root).resolve()
        self.sessions_root = self.app_root / "sessions"

        self._worker_thread: QThread | None = None
        self._runner = None
        self._busy = False
        self._assistant: AssistantMessage | None = None
        self._tool_widgets: dict[str, ToolCallWidget] = {}

        self.approval = ApprovalService(
            handler=self._on_approval_request,
            auto_approve=self.config.shell_auto_approve,
        )
        self.approvalRequested.connect(self._show_approval_dialog)

        self.store = SessionStore(self.sessions_root)
        self._skills = self._load_skills()
        self.registry = self._create_registry()
        self.session = self._initial_session()
        self._build_ui()
        self._connect_sidebar()
        self._activate_session(self.session)
        self.sidebar.set_skills(self._skills)

        self.mcp = MCPManager(self.config, self.workspace)
        self.mcp.bind_registry(self.registry)
        self.mcpReady.connect(self._on_mcp_ready)
        self.sidebar.set_mcp_servers(list(self.mcp.servers.values()))
        if len(self.mcp):
            threading.Thread(
                target=self._start_mcp_servers,
                name="mcp-start",
                daemon=True,
            ).start()

    # ------------------------------------------------------------------ UI

    def _build_ui(self) -> None:
        self.setMinimumSize(900, 620)

        central = QWidget(self)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.sidebar = Sidebar(central)
        root.addWidget(self.sidebar)

        content = QWidget(central)
        content_layout = QVBoxLayout(content)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(0)

        header = QWidget()
        header.setFixedHeight(56)
        header_row = QHBoxLayout(header)
        header_row.setContentsMargins(10, 6, 14, 6)
        header_row.setSpacing(4)

        self.sidebar_toggle_button = QToolButton()
        self.sidebar_toggle_button.setText("☰")
        self.sidebar_toggle_button.setToolTip("사이드바 표시/숨기기")
        self.sidebar_toggle_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.sidebar_toggle_button.setStyleSheet("font-size: 15px;")
        self.sidebar_toggle_button.clicked.connect(self._toggle_sidebar)
        header_row.addWidget(self.sidebar_toggle_button)

        self.session_title_label = QLabel(self.session.title or "새 대화")
        self.session_title_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.session_title_label.setStyleSheet(
            f"font-size: 13px; font-weight: 600; color: {COLOR['text']};"
        )
        header_row.addWidget(self.session_title_label, 1)

        self.status_label = QLabel("준비됨")
        self.status_label.setStyleSheet(f"color: {COLOR['muted']}; font-size: 12px;")
        header_row.addWidget(self.status_label)

        self.auto_approve_combo = QComboBox()
        self.auto_approve_combo.addItem("매번 묻기", False)
        self.auto_approve_combo.addItem("항상 자동 승인", True)
        self.auto_approve_combo.setToolTip(
            "셸 명령 실행 전 승인 방식입니다. '항상 자동 승인'이면 확인 없이 바로 실행됩니다."
        )
        self.auto_approve_combo.setCurrentIndex(1 if self.config.shell_auto_approve else 0)
        self.auto_approve_combo.currentIndexChanged.connect(self._on_auto_approve_mode_changed)
        header_row.addWidget(self.auto_approve_combo)
        combo_arrow = QLabel("▾")
        combo_arrow.setStyleSheet(f"color: {COLOR['muted']}; font-size: 12px; padding-top: 2px;")
        header_row.addWidget(combo_arrow)
        header_row.addSpacing(4)

        self.stop_button = QToolButton()
        self.stop_button.setText("중단")
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._request_stop)
        header_row.addWidget(self.stop_button)

        self.mcp_button = QToolButton()
        self.mcp_button.setText("MCP")
        self.mcp_button.setToolTip("MCP 서버 등록/실행/중단/재연결")
        self.mcp_button.clicked.connect(self._open_mcp_dialog)
        header_row.addWidget(self.mcp_button)

        self.settings_button = QToolButton()
        self.settings_button.setText("⚙")
        self.settings_button.setToolTip("설정")
        self.settings_button.setStyleSheet("font-size: 14px;")
        self.settings_button.clicked.connect(self._open_settings)
        header_row.addWidget(self.settings_button)

        content_layout.addWidget(header)

        self.chat = ChatView()
        content_layout.addWidget(self.chat, 1)

        composer_outer = QWidget()
        composer_outer_layout = QHBoxLayout(composer_outer)
        composer_outer_layout.setContentsMargins(24, 4, 24, 18)
        composer_outer_layout.setSpacing(0)
        composer_outer_layout.addStretch(1)

        self.composer = QFrame()
        self.composer.setObjectName("composer")
        self.composer.setMaximumWidth(800)
        shadow = QGraphicsDropShadowEffect(self.composer)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 6)
        shadow.setColor(QColor(60, 50, 40, 26))
        self.composer.setGraphicsEffect(shadow)
        composer_layout = QVBoxLayout(self.composer)
        composer_layout.setContentsMargins(16, 10, 12, 10)
        composer_layout.setSpacing(0)

        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setObjectName("promptEdit")
        self.prompt_edit.setPlaceholderText(
            "무엇이든 물어보세요. 사이드바의 스킬을 더블클릭하면 프롬프트에 참조가 추가됩니다."
        )
        self.prompt_edit.setFixedHeight(46)
        self.prompt_edit.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.prompt_edit.keyPressEvent = self._on_prompt_key_press  # type: ignore[method-assign]
        self.prompt_edit.textChanged.connect(self._adjust_prompt_height)
        composer_layout.addWidget(self.prompt_edit)

        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(2, 0, 0, 0)
        bottom_row.setSpacing(8)
        hint = QLabel("Enter로 전송 · Shift+Enter로 줄바꿈")
        hint.setStyleSheet(f"color: {COLOR['placeholder']}; font-size: 11px;")
        bottom_row.addWidget(hint)
        bottom_row.addStretch(1)

        self.send_button = QToolButton()
        self.send_button.setText("↑")
        self.send_button.setToolTip("보내기")
        self.send_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_button.setFixedSize(34, 34)
        self.send_button.setStyleSheet(
            "QToolButton { background-color: #D97757; color: #FFFFFF; border: none;"
            " border-radius: 17px; font-size: 16px; font-weight: 700; padding: 0; }"
            "QToolButton:hover { background-color: #C96744; }"
            "QToolButton:pressed { background-color: #B95E3E; }"
            "QToolButton:disabled { background-color: #E7C9BC; color: #FBF5F1; }"
        )
        self.send_button.clicked.connect(self._send)
        bottom_row.addWidget(self.send_button)
        composer_layout.addLayout(bottom_row)

        composer_outer_layout.addWidget(self.composer, 10)
        composer_outer_layout.addStretch(1)
        content_layout.addWidget(composer_outer)

        root.addWidget(content, 1)
        self.setCentralWidget(central)

    def _toggle_sidebar(self) -> None:
        self.sidebar.setVisible(not self.sidebar.isVisible())

    def _adjust_prompt_height(self) -> None:
        QTimer.singleShot(0, self._apply_prompt_height)

    def _apply_prompt_height(self) -> None:
        document = self.prompt_edit.document()
        doc_layout = document.documentLayout()
        content_height = sum(
            doc_layout.blockBoundingRect(document.findBlockByNumber(index)).height()
            for index in range(document.blockCount())
        )
        height = max(46, min(int(content_height) + 30, 200))
        self.prompt_edit.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAsNeeded
            if int(content_height) + 30 > 200
            else Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        if height != self.prompt_edit.height():
            self.prompt_edit.setFixedHeight(height)
            # 중첩 레이아웃이 즉시 높이 변화를 반영하도록 위로 올라가며 활성화한다.
            node = self.composer
            while node is not None:
                node_layout = node.layout()
                if node_layout is not None:
                    node_layout.invalidate()
                    node_layout.activate()
                node = node.parentWidget()

    def _connect_sidebar(self) -> None:
        self.sidebar.sessionSelected.connect(self._on_session_selected)
        self.sidebar.newSessionRequested.connect(self._new_session)
        self.sidebar.skillSelected.connect(self._insert_skill_reference)
        self.sidebar.renameRequested.connect(self._rename_session)
        self.sidebar.deleteRequested.connect(self._delete_session)
        self.sidebar.mcpConnectionRequested.connect(self._toggle_mcp_connection)

    # --------------------------------------------------------------- helpers

    def _skill_dirs(self) -> list[Path]:
        directories: list[Path] = []
        for raw in self.config.skills_dirs:
            path = Path(raw).expanduser()
            if not path.is_absolute():
                path = self.app_root / path
            directories.append(path.resolve())
        if not directories:
            directories.append((self.app_root / "skills").resolve())
        return directories

    def _load_skills(self) -> list[Skill]:
        return load_skills([path for path in self._skill_dirs() if path.is_dir()])

    def _refresh_skills(self) -> None:
        self._skills = self._load_skills()
        self.sidebar.set_skills(self._skills)

    def _create_registry(self) -> ToolRegistry:
        registry = ToolRegistry()
        for tool in create_filesystem_tools(self.workspace, self.config, execution_root=self.app_root):
            registry.register(tool)
        skill_dirs = self._skill_dirs()
        registry.register(create_load_skill_tool(skill_dirs))
        registry.register(create_skill_creator_tool(skill_dirs, self.app_root))
        shell_tool = ShellTool(
            self.workspace,
            approval=self.approval,
            auto_approve=self.config.shell_auto_approve,
        )
        registry.register(
            Tool(
                name="run_shell",
                description="작업 공간에서 셸 명령을 실행하고 표준 출력/오류와 종료 코드를 반환합니다. 파괴적이거나 의심스러운 명령은 사용자 승인이 필요합니다.",
                parameters={
                    "type": "object",
                    "properties": {
                        "command": {"type": "string", "description": "실행할 명령"},
                        "timeout": {
                            "type": "integer",
                            "description": "최대 실행 시간(초, 기본 120)",
                        },
                        "cwd": {
                            "type": "string",
                            "description": "작업 공간 기준 하위 디렉터리 (기본 작업 공간 루트)",
                        },
                    },
                    "required": ["command"],
                },
                handler=shell_tool,
            )
        )
        registry.register(
            create_add_mcp_server_tool(
                lambda: getattr(self, "mcp", None),
                on_changed=lambda: self.mcpReady.emit(),
            )
        )
        mcp = getattr(self, "mcp", None)
        if mcp is not None:
            mcp.register_tools(registry)
        return registry

    def _initial_session(self) -> Session:
        summaries = self.store.summaries(workspace=self.workspace)
        if summaries:
            session = self.store.load(summaries[0].id)
            if session is not None:
                return session
        return self.store.create(model=self.config.model, workspace=str(self.workspace))

    def _system_prompt(self) -> str:
        mcp_servers = [
            {"name": state.name, "tool_count": len(state.tools), "state": state.state}
            for state in self.mcp.servers.values()
            if state.state == "ready"
        ]
        return build_system_prompt(
            self.workspace,
            self.registry.schemas(),
            self._skills,
            mcp_servers,
            execution_root=self.app_root,
        )

    def _start_mcp_servers(self) -> None:
        try:
            self.mcp.start_all()
        finally:
            self.mcpReady.emit()

    def _on_mcp_ready(self) -> None:
        added = self.mcp.register_tools(self.registry)
        self.sidebar.set_mcp_servers(list(self.mcp.servers.values()))
        if added and not self._busy:
            self._set_status(f"MCP 도구 {added}개를 등록했습니다.")

    def _open_mcp_dialog(self) -> None:
        dialog = MCPDialog(self.mcp, on_changed=self._refresh_mcp_sidebar, parent=self)
        dialog.exec()

    def _refresh_mcp_sidebar(self) -> None:
        self.sidebar.set_mcp_servers(list(self.mcp.servers.values()))

    def _toggle_mcp_connection(self, name: str, connect: bool) -> None:
        if self._busy:
            self._set_status("에이전트 실행 중에는 MCP 연결을 변경할 수 없습니다.")
            return
        state = self.mcp.get_state(name)
        if state is None:
            return
        ok = self.mcp.set_connected(name, connect)
        self._refresh_mcp_sidebar()
        if connect:
            if ok:
                self._set_status(f"MCP '{name}' 연결됨 · 도구 {state.tool_count}개")
            else:
                self._set_status(f"MCP '{name}' 연결 실패: {state.error or state.state}")
        else:
            self._set_status(f"MCP '{name}' 연결을 끊었습니다.")

    def _refresh_mcp_tools(self) -> int:
        mcp = getattr(self, "mcp", None)
        if mcp is None:
            return 0
        added = mcp.refresh_tools(self.registry)
        if added:
            self.sidebar.set_mcp_servers(list(mcp.servers.values()))
        return added

    def _set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.send_button.setEnabled(not busy)
        self.stop_button.setEnabled(busy)
        self.settings_button.setEnabled(not busy)
        self.sidebar.set_busy(busy)
        if busy:
            self._set_status("에이전트 실행 중...")

    def _select_sidebar_session(self, session_id: str) -> None:
        self.sidebar.select_session(session_id)

    def _activate_session(self, session: Session) -> None:
        self.session = session
        self.chat.clear()
        self._assistant = None
        self._tool_widgets.clear()
        self._render_history(session)
        self.session_title_label.setText(session.title or "새 대화")
        self.sidebar.set_sessions(self.store.summaries(workspace=self.workspace))
        self._select_sidebar_session(session.id)
        self._set_status("준비됨")

    def _render_history(self, session: Session) -> None:
        tool_widgets: dict[str, ToolCallWidget] = {}
        for message in session.messages:
            if message.role == "user":
                self.chat.reset_assistant()
                if message.content.strip():
                    self.chat.append_user(message.content)
            elif message.role == "assistant":
                if not message.content.strip() and not message.tool_calls:
                    continue
                assistant = self.chat.ensure_assistant()
                if message.content.strip():
                    assistant.append(message.content)
                    assistant.flush()
                for call in message.tool_calls:
                    widget = ToolCallWidget(call.name, call.arguments)
                    assistant.add_tool(widget)
                    tool_widgets[call.id] = widget
            elif message.role == "tool":
                widget = tool_widgets.pop(message.tool_call_id or "", None)
                if widget is None:
                    if not message.content.strip():
                        continue
                    assistant = self.chat.ensure_assistant()
                    widget = ToolCallWidget(message.name or "도구", "")
                    assistant.add_tool(widget)
                is_error = message.content.startswith(
                    ("오류:", "도구 실행 중 오류:", "[시간 초과]", "[중단됨]")
                )
                widget.set_result(message.content, is_error, message.duration)
        self.chat.reset_assistant()

    # -------------------------------------------------------------- actions

    def _send(self) -> None:
        if self._busy:
            return
        text = self.prompt_edit.toPlainText().strip()
        if not text:
            return

        try:
            client = OpenAICompatibleClient(
                base_url=self.config.base_url,
                api_key=self.config.api_key,
                model=self.config.model,
            )
        except LLMError as exc:
            QMessageBox.warning(self, "API 오류", str(exc))
            return

        self.prompt_edit.clear()
        self.session.messages.append(Message.user(text))
        if self.session.model != self.config.model:
            self.session.model = self.config.model
        if self.session.workspace != str(self.workspace):
            self.session.workspace = str(self.workspace)
        self.store.auto_title(self.session)
        self.store.save(self.session)
        self._refresh_mcp_tools()
        self._refresh_skills()

        self.chat.reset_assistant()
        self.chat.append_user(text)
        self._assistant = self.chat.ensure_assistant()
        self._tool_widgets.clear()
        self._set_busy(True)
        self._set_status("모델 응답 대기 중...")

        thread = QThread(self)
        runner = AgentRunner(
            client,
            self.registry,
            approval=self.approval,
            store=self.store,
            max_iterations=self.config.max_iterations,
            system_prompt=self._system_prompt(),
            session=self.session,
        )
        runner.moveToThread(thread)

        thread.started.connect(runner.start)
        runner.text_delta.connect(self._on_text_delta)
        runner.assistant_complete.connect(self._on_assistant_complete)
        runner.tool_started.connect(self._on_tool_started)
        runner.tool_finished.connect(self._on_tool_finished)
        runner.tool_cancelled.connect(self._on_tool_cancelled)
        runner.error.connect(self._on_runner_error)
        runner.finished.connect(self._on_runner_finished)
        thread.finished.connect(self._on_thread_finished)

        self._worker_thread = thread
        self._runner = runner
        thread.start()

    def _on_text_delta(self, text: str) -> None:
        assistant = self.chat.ensure_assistant()
        assistant.append(text)
        self._set_status("응답 생성 중...")

    def _on_assistant_complete(self) -> None:
        if self._assistant is not None:
            self._assistant.flush()

    def _on_tool_started(self, call_id: str, name: str, arguments: str) -> None:
        widget = ToolCallWidget(name, arguments)
        self.chat.add_tool_widget(widget)
        self._tool_widgets[call_id] = widget
        self._set_status(f"{name} 실행 중...")

    def _on_tool_finished(self, call_id: str, result: str, is_error: bool, duration: float) -> None:
        widget = self._tool_widgets.pop(call_id, None)
        if widget is not None:
            widget.set_result(result, is_error, duration)

    def _on_tool_cancelled(self, call_id: str, duration: float) -> None:
        widget = self._tool_widgets.pop(call_id, None)
        removed = self.chat.remove_tool_widget(widget)
        if removed is None:
            return
        if self._assistant is removed:
            self._assistant = None
        for other_id, other in list(self._tool_widgets.items()):
            if other is removed or removed.isAncestorOf(other):
                del self._tool_widgets[other_id]

    def _on_runner_error(self, message: str) -> None:
        self._set_status("오류 발생")
        QMessageBox.warning(self, "에이전트 오류", message)

    def _on_runner_finished(self) -> None:
        if self._assistant is not None:
            self._assistant.flush()
        self._set_busy(False)
        self._set_status("준비됨")
        if self._worker_thread is not None and self._worker_thread.isRunning():
            self._worker_thread.quit()
        self.session_title_label.setText(self.session.title or "새 대화")
        self.sidebar.set_sessions(self.store.summaries(workspace=self.workspace))
        self._refresh_skills()

    def _on_thread_finished(self) -> None:
        thread = self.sender()
        if not isinstance(thread, QThread):
            thread = self._worker_thread
        if thread is None:
            return
        if thread is not self._worker_thread:
            thread.deleteLater()
            return
        self._worker_thread = None
        self._runner = None
        thread.deleteLater()

    def _request_stop(self) -> None:
        if self._runner is not None:
            self._runner.request_stop()
        self.approval.cancel_all()
        self._set_status("중단 요청됨...")

    # ----------------------------------------------------------- session ops

    def _new_session(self) -> None:
        session = self.store.create(model=self.config.model, workspace=str(self.workspace))
        self._activate_session(session)

    def _on_session_selected(self, session_id: str) -> None:
        if self._busy:
            return
        session = self.store.load(session_id)
        if session is not None:
            self._activate_session(session)

    def _rename_session(self) -> None:
        session_id = self.sidebar.selected_session_id()
        if not session_id:
            return
        title, accepted = QInputDialog.getText(
            self,
            "세션 이름 변경",
            "이름",
            text=self.session.title if self.session.id == session_id else "",
        )
        if not accepted:
            return
        new_title = title.strip()
        if not new_title:
            return
        if self.store.rename(session_id, new_title):
            if self.session.id == session_id:
                self.session.title = new_title
                self.session.title_manual = True
                self.session_title_label.setText(new_title)
            self.sidebar.set_sessions(self.store.summaries(workspace=self.workspace))

    def _delete_session(self) -> None:
        session_id = self.sidebar.selected_session_id()
        if not session_id:
            return
        answer = QMessageBox.question(
            self,
            "세션 삭제",
            "이 대화를 삭제할까요? 이 작업은 되돌릴 수 없습니다.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.store.delete(session_id)
        if self.session.id == session_id:
            replacement = self.store.create(
                model=self.config.model,
                workspace=str(self.workspace),
            )
            self._activate_session(replacement)
        else:
            self.sidebar.set_sessions(self.store.summaries(workspace=self.workspace))
            self._set_status("세션을 삭제했습니다.")

    def _insert_skill_reference(self, name: str) -> None:
        current = self.prompt_edit.toPlainText()
        if current and not current.endswith(" "):
            current += " "
        self.prompt_edit.setPlainText(current + f"[{name}] ")
        self.prompt_edit.setFocus()

    def _on_auto_approve_mode_changed(self, _index: int) -> None:
        enabled = bool(self.auto_approve_combo.currentData())
        self.approval.set_auto_approve(enabled)
        self.config.shell_auto_approve = enabled
        self.config.save()
        self._set_status("실행 승인: 항상 자동 승인" if enabled else "실행 승인: 매번 묻기")

    def _sync_auto_approve_combo(self) -> None:
        self.auto_approve_combo.blockSignals(True)
        self.auto_approve_combo.setCurrentIndex(1 if self.config.shell_auto_approve else 0)
        self.auto_approve_combo.blockSignals(False)

    def _switch_workspace(self, new_workspace: Path) -> None:
        """작업 공간과 그에 종속된 모든 실행 상태를 즉시 교체한다."""
        if new_workspace == self.workspace:
            return
        old_mcp = getattr(self, "mcp", None)
        if old_mcp is not None:
            try:
                old_mcp.shutdown()
            except Exception:
                pass
        self.workspace = new_workspace
        self._skills = self._load_skills()
        self.sidebar.set_skills(self._skills)
        self.mcp = MCPManager(self.config, new_workspace)
        self.mcp.bind_registry(self.registry)
        self.registry = self._create_registry()
        self.mcp.bind_registry(self.registry)
        self.sidebar.set_mcp_servers(list(self.mcp.servers.values()))
        if len(self.mcp):
            threading.Thread(
                target=self._start_mcp_servers,
                name="mcp-start",
                daemon=True,
            ).start()
        self._set_status(f"작업 공간을 {new_workspace}로 변경했습니다.")
        self.sidebar.set_sessions(self.store.summaries(workspace=self.workspace))
        if self.session.id not in [s.id for s in self.store.summaries(workspace=self.workspace)]:
            # workspace에 속한 세션이 없으면 첫 세션 활성화
            first = self.store.summaries(workspace=self.workspace)[0] if self.store.summaries(workspace=self.workspace) else None
            if first:
                self._activate_session(self.store.load(first.id))

    def _open_settings(self) -> None:
        dialog = SettingsDialog(self.config, self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.config = dialog.config
            mcp = getattr(self, "mcp", None)
            if mcp is not None:
                mcp.config = self.config
            self.approval.set_auto_approve(dialog.config.shell_auto_approve)
            self._sync_auto_approve_combo()
            new_workspace = Path(
                self.config.workspace or Path(__file__).resolve().parents[1]
            ).resolve()
            self._switch_workspace(new_workspace)
            self._set_status("설정을 저장했습니다.")

    def _on_prompt_key_press(self, event) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            newline_modifiers = (
                Qt.KeyboardModifier.AltModifier
                | Qt.KeyboardModifier.ShiftModifier
                | Qt.KeyboardModifier.ControlModifier
            )
            if event.modifiers() & newline_modifiers:
                self.prompt_edit.insertPlainText("\n")
            else:
                self._send()
            event.accept()
            return
        QPlainTextEdit.keyPressEvent(self.prompt_edit, event)

    # ------------------------------------------------------------ approval

    def _on_approval_request(self, token: str, request: ApprovalRequest) -> None:
        # 이 메서드는 워커 스레드에서 호출된다. 위젯이 있는 다이얼로그를
        # 워커 스레드에서 직접 만들 수 없으므로 시그널로 UI 스레드에 위임한다.
        self.approvalRequested.emit(token, request.command, request.cwd)

    @pyqtSlot(str, str, str)
    def _show_approval_dialog(self, token: str, command: str, cwd: str) -> None:
        dialog = ApprovalDialog(ApprovalRequest(command, cwd), self)
        result = dialog.exec()
        if result == QDialog.DialogCode.Accepted:
            self.approval.respond(token, dialog.approved, dialog.remember)
        else:
            self.approval.respond(token, False)

    def closeEvent(self, event) -> None:
        if self._runner is not None:
            self._runner.request_stop()
        self.approval.cancel_all()
        if self._worker_thread is not None and self._worker_thread.isRunning():
            self._worker_thread.quit()
            self._worker_thread.wait(1000)
        mcp = getattr(self, "mcp", None)
        if mcp is not None:
            try:
                mcp.shutdown()
            except Exception:
                pass
        event.accept()


if __name__ == "__main__":
    from PyQt6.QtWidgets import QApplication

    from ui.theme import apply_theme

    app = QApplication([])
    app.setWindowIcon(logo_icon())
    apply_theme(app)
    window = MainWindow()
    window.show()
    raise SystemExit(app.exec())
