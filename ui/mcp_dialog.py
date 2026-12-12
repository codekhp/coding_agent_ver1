"""실행 중 MCP 서버를 등록/실행/중단/재연결/삭제하는 관리 다이얼로그."""
from __future__ import annotations

import shlex
import threading
from collections.abc import Callable

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from agent.config import MCPServerConfig
from agent.mcp.manager import MCPManager


class _OpSignals(QObject):
    operation_done = pyqtSignal(str)


class MCPDialog(QDialog):
    """프로그램 재시작 없이 MCP 서버를 관리하는 다이얼로그."""

    def __init__(
        self,
        manager: MCPManager,
        on_changed: Callable[[], None] | None = None,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("MCP 서버 관리")
        self.resize(660, 540)
        self._manager = manager
        self._on_changed = on_changed
        self._signals = _OpSignals(self)
        self._signals.operation_done.connect(self._on_operation_done)
        self._thread: threading.Thread | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(8)

        title = QLabel("MCP 서버 관리")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)

        layout.addWidget(QLabel("등록된 MCP 서버"))
        self.server_list = QListWidget()
        self.server_list.itemSelectionChanged.connect(self._update_buttons)
        self.server_list.itemSelectionChanged.connect(self._update_tool_list)
        layout.addWidget(self.server_list, 1)

        layout.addWidget(QLabel("제공 도구"))
        self.tool_list = QListWidget()
        self.tool_list.setFixedHeight(110)
        layout.addWidget(self.tool_list)

        button_row = QHBoxLayout()
        self.start_button = QPushButton("실행")
        self.start_button.clicked.connect(lambda: self._run_operation("start"))
        button_row.addWidget(self.start_button)
        self.restart_button = QPushButton("재연결")
        self.restart_button.clicked.connect(lambda: self._run_operation("restart"))
        button_row.addWidget(self.restart_button)
        self.stop_button = QPushButton("중단")
        self.stop_button.clicked.connect(lambda: self._run_operation("stop"))
        button_row.addWidget(self.stop_button)
        self.remove_button = QPushButton("삭제")
        self.remove_button.clicked.connect(lambda: self._run_operation("remove"))
        button_row.addWidget(self.remove_button)
        button_row.addStretch(1)
        self.reload_button = QPushButton("설정 다시 읽기")
        self.reload_button.clicked.connect(lambda: self._run_operation("reload"))
        button_row.addWidget(self.reload_button)
        self.refresh_button = QPushButton("새로고침")
        self.refresh_button.clicked.connect(self.refresh)
        button_row.addWidget(self.refresh_button)
        layout.addLayout(button_row)

        form_title = QLabel("새 MCP 서버 등록")
        form_title.setStyleSheet("font-weight: 700; padding-top: 8px;")
        layout.addWidget(form_title)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        self.name_edit = QLineEdit()
        form.addRow("이름", self.name_edit)
        self.command_edit = QLineEdit()
        self.command_edit.setPlaceholderText("예: node node_mcp/server.js")
        form.addRow("명령", self.command_edit)
        self.args_edit = QLineEdit()
        self.args_edit.setPlaceholderText("예: -m mcp_server.server")
        form.addRow("인수", self.args_edit)
        self.description_edit = QLineEdit()
        form.addRow("설명", self.description_edit)
        self.enabled_check = QCheckBox("자동 시작 활성화")
        self.enabled_check.setChecked(True)
        form.addRow("", self.enabled_check)
        layout.addLayout(form)

        self.add_button = QPushButton("서버 추가")
        self.add_button.setProperty("variant", "primary")
        self.add_button.setMaximumWidth(160)
        self.add_button.clicked.connect(self._add_server)
        add_row = QHBoxLayout()
        add_row.addWidget(self.add_button)
        add_row.addStretch(1)
        layout.addLayout(add_row)

        self.status_label = QLabel("준비됨")
        self.status_label.setStyleSheet("color: #6B6860;")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        close_row = QHBoxLayout()
        close_row.addStretch(1)
        close_button = QPushButton("닫기")
        close_button.clicked.connect(self.accept)
        close_row.addWidget(close_button)
        layout.addLayout(close_row)

        self.refresh()
        self._update_buttons()
        if self._manager.config_changed_on_disk():
            self._run_operation("reload")

    # ------------------------------------------------------------- helpers

    def _selected_name(self) -> str | None:
        item = self.server_list.currentItem()
        if item is None:
            return None
        value = item.data(Qt.ItemDataRole.UserRole)
        return str(value) if value else None

    def _set_busy(self, busy: bool) -> None:
        for button in (
            self.start_button,
            self.restart_button,
            self.stop_button,
            self.remove_button,
            self.reload_button,
            self.add_button,
        ):
            button.setEnabled(not busy)
        self.server_list.setEnabled(not busy)

    def _update_buttons(self) -> None:
        has_selection = self._selected_name() is not None
        for button in (self.start_button, self.restart_button, self.stop_button, self.remove_button):
            button.setEnabled(has_selection)

    def _select_server(self, name: str) -> None:
        for row in range(self.server_list.count()):
            item = self.server_list.item(row)
            if item is not None and str(item.data(Qt.ItemDataRole.UserRole)) == name:
                self.server_list.setCurrentRow(row)
                return

    def _update_tool_list(self) -> None:
        self.tool_list.clear()
        name = self._selected_name()
        state = self._manager.get_state(name) if name else None
        if state is None:
            self.tool_list.addItem("서버를 선택하세요")
            return
        if not state.tools:
            self.tool_list.addItem("(표시할 도구 없음 — 서버를 실행하세요)")
            return
        for tool in state.tools:
            if not isinstance(tool, dict):
                continue
            tool_name = str(tool.get("name") or "")
            if not tool_name:
                continue
            description = str(tool.get("description") or "").strip()
            text = f"{tool_name} — {description}" if description else tool_name
            item = QListWidgetItem(text)
            item.setToolTip(description or tool_name)
            self.tool_list.addItem(item)

    def _notify_changed(self) -> None:
        if self._on_changed is not None:
            self._on_changed()

    # ------------------------------------------------------------- list

    def refresh(self) -> None:
        current = self._selected_name()
        self.server_list.clear()
        for status in self._manager.status_list():
            name = str(status.get("name") or "")
            state = str(status.get("state") or "")
            tool_count = int(status.get("tool_count") or 0)
            text = f"{name} — {state}"
            if tool_count:
                text += f" ({tool_count}개 도구)"
            item = QListWidgetItem(text)
            item.setData(Qt.ItemDataRole.UserRole, name)
            tooltip_parts = [str(status.get("command") or "")]
            tool_names = status.get("tool_names") or []
            if tool_names:
                tooltip_parts.append("도구: " + ", ".join(str(n) for n in tool_names))
            if status.get("error"):
                tooltip_parts.append(str(status["error"]))
            elif status.get("description"):
                tooltip_parts.append(str(status["description"]))
            item.setToolTip("\n".join(p for p in tooltip_parts if p))
            self.server_list.addItem(item)
            if name == current:
                self.server_list.setCurrentItem(item)
        if not self.server_list.count():
            self.server_list.addItem("등록된 MCP 서버 없음")
        self._update_buttons()
        self._update_tool_list()

    # ------------------------------------------------------------- actions

    @staticmethod
    def _split_args(text: str) -> list[str]:
        """Windows 경로(백슬래시)를 보존하면서 따옴표로 감싼 인수를 처리한다."""
        if not text:
            return []
        try:
            parts = shlex.split(text, posix=False)
        except ValueError:
            parts = text.split()
        cleaned: list[str] = []
        for part in parts:
            if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'":
                part = part[1:-1]
            cleaned.append(part)
        return cleaned

    def _add_server(self) -> None:
        name = self.name_edit.text().strip()
        command = self.command_edit.text().strip()
        if not name or not command:
            self.status_label.setText("이름과 명령을 입력하세요.")
            return
        raw_args = self.args_edit.text().strip()
        args = self._split_args(raw_args)
        command_parts = self._split_args(command)
        if command_parts:
            # "node node_mcp/server.js"처럼 명령줄 전체를 명령 칸에 넣은 경우도 지원한다.
            command = command_parts[0]
            args = command_parts[1:] + args
        config = MCPServerConfig(
            command=command,
            args=args,
            enabled=self.enabled_check.isChecked(),
            description=self.description_edit.text().strip(),
        )
        try:
            self._manager.add_server(name, config)
        except ValueError as exc:
            self.status_label.setText(f"등록 실패: {exc}")
            return
        self.name_edit.clear()
        self.command_edit.clear()
        self.args_edit.clear()
        self.description_edit.clear()
        self.refresh()
        self._select_server(name)
        self._notify_changed()
        self.status_label.setText(f"'{name}' 서버를 등록했습니다. 설정을 다시 읽고 시작합니다...")
        self._run_operation("add")

    def _run_operation(self, action: str) -> None:
        name = self._selected_name()
        if action != "reload" and name is None:
            self.status_label.setText("서버를 선택하세요.")
            return
        if action == "remove":
            answer = QMessageBox.question(
                self,
                "MCP 서버 삭제",
                f"'{name}' 서버를 삭제할까요? config.json에서도 제거됩니다.",
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._set_busy(True)
        self.status_label.setText(
            "config.json을 다시 읽는 중..." if action == "reload" else f"'{name}' 서버 처리 중..."
        )

        def worker() -> None:
            try:
                if action == "reload":
                    summary = self._manager.reload_from_config()
                    parts = []
                    if summary["added"]:
                        parts.append("추가·실행: " + ", ".join(summary["added"]))
                    if summary["restarted"]:
                        parts.append("재연결: " + ", ".join(summary["restarted"]))
                    if summary["updated"]:
                        parts.append("설정 반영: " + ", ".join(summary["updated"]))
                    if summary["removed"]:
                        parts.append("삭제: " + ", ".join(summary["removed"]))
                    message = "설정 반영 완료: " + ("; ".join(parts) if parts else "변경 없음")
                elif action == "add":
                    on_disk = self._manager.config.load().mcp_servers
                    summary = (
                        self._manager.reload_from_config()
                        if name in on_disk
                        else {"added": [], "removed": [], "restarted": [], "updated": []}
                    )
                    ok = self._manager.start_server(name) if name in self._manager.servers else False
                    parts = []
                    if summary["added"]:
                        parts.append("추가·실행: " + ", ".join(summary["added"]))
                    if summary["restarted"]:
                        parts.append("재연결: " + ", ".join(summary["restarted"]))
                    if summary["updated"]:
                        parts.append("설정 반영: " + ", ".join(summary["updated"]))
                    if summary["removed"]:
                        parts.append("삭제: " + ", ".join(summary["removed"]))
                    reload_note = "; ".join(parts) if parts else "변경 없음"
                    message = (
                        f"'{name}' 서버를 등록했습니다. 설정 다시 읽기: {reload_note}. "
                        + ("시작했습니다." if ok else "시작 실패 (상태 확인).")
                    )
                elif action == "start":
                    ok = self._manager.start_server(name)
                    message = f"'{name}' 서버를 시작했습니다." if ok else f"'{name}' 서버 시작 실패 (상태 확인)."
                elif action == "restart":
                    ok = self._manager.restart_server(name)
                    message = f"'{name}' 서버를 재연결했습니다." if ok else f"'{name}' 서버 재연결 실패 (상태 확인)."
                elif action == "stop":
                    self._manager.stop_server(name)
                    message = f"'{name}' 서버를 중단했습니다."
                else:
                    self._manager.remove_server(name)
                    message = f"'{name}' 서버를 삭제했습니다."
            except Exception as exc:  # 작업 스레드 예외를 UI로 전달한다.
                message = f"오류: {type(exc).__name__}: {exc}"
            self._signals.operation_done.emit(message)

        self._thread = threading.Thread(target=worker, name=f"mcp-{action}", daemon=True)
        self._thread.start()

    def _on_operation_done(self, message: str) -> None:
        self._set_busy(False)
        self.status_label.setText(message)
        self.refresh()
        self._notify_changed()
