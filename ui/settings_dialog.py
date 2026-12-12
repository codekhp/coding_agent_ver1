"""설정 다이얼로그."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QApplication,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
)

from agent.config import Config
from agent.llm import OpenAICompatibleClient


class SettingsDialog(QDialog):
    def __init__(self, config: Config, parent=None) -> None:
        super().__init__(parent)
        self.config = Config.load() if not config else config
        self.setWindowTitle("설정")
        self.setMinimumWidth(580)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 20)
        layout.setSpacing(14)

        title = QLabel("설정")
        title.setStyleSheet("font-size: 18px; font-weight: 600;")
        layout.addWidget(title)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignLeft)
        form.setHorizontalSpacing(16)
        form.setVerticalSpacing(10)

        self.model_edit = QLineEdit(self.config.model)
        self.base_url_edit = QLineEdit(self.config.base_url)
        self.api_key_edit = QLineEdit(self.config.api_key)
        self.api_key_edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.workspace_edit = QLineEdit(self.config.workspace)
        self.workspace_edit.setToolTip("에이전트가 읽기/쓰기 도구를 제한할 루트 디렉터리입니다.")
        self.iterations_spin = QSpinBox()
        self.iterations_spin.setRange(1, 1000000)
        self.iterations_spin.setValue(max(1, self.config.max_iterations))

        self.browse_button = QPushButton("찾아보기...")
        self.browse_button.clicked.connect(self._browse_workspace)

        workspace_row = QHBoxLayout()
        workspace_row.addWidget(self.workspace_edit)
        workspace_row.addWidget(self.browse_button)
        form.addRow(QLabel("모델"), self.model_edit)
        form.addRow(QLabel("API 주소"), self.base_url_edit)
        form.addRow(QLabel("API 키"), self.api_key_edit)
        form.addRow(QLabel("작업 공간"), workspace_row)
        form.addRow(QLabel("최대 반복 횟수"), self.iterations_spin)

        self.auto_approve_combo = QComboBox()
        self.auto_approve_combo.addItem("매번 묻기 (승인 다이얼로그 표시)", False)
        self.auto_approve_combo.addItem("항상 자동 승인 (묻지 않고 모두 실행)", True)
        self.auto_approve_combo.setCurrentIndex(1 if self.config.shell_auto_approve else 0)
        auto_row = QHBoxLayout()
        auto_row.setContentsMargins(0, 0, 0, 0)
        auto_row.setSpacing(6)
        auto_row.addWidget(self.auto_approve_combo, 1)
        auto_arrow = QLabel("▾")
        auto_arrow.setStyleSheet("color: #8D897C; font-size: 11px;")
        auto_row.addWidget(auto_arrow)
        form.addRow(QLabel("셸 명령 실행 승인"), auto_row)
        layout.addLayout(form)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #6B6860;")
        layout.addWidget(self.status_label)

        self.test_button = QPushButton("연결 테스트")
        self.test_button.clicked.connect(self._test_connection)
        test_row = QHBoxLayout()
        test_row.addWidget(self.test_button)
        test_row.addStretch(1)
        layout.addLayout(test_row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        save_button.setText("저장")
        save_button.setProperty("variant", "primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("취소")
        buttons.accepted.connect(self._on_save)
        buttons.rejected.connect(self._cancel)
        layout.addWidget(buttons)

    def _browse_workspace(self) -> None:
        path = QFileDialog.getExistingDirectory(
            self, "작업 공간 선택", self.workspace_edit.text() or str(Path.home())
        )
        if path:
            self.workspace_edit.setText(path)

    def _test_connection(self) -> None:
        self.status_label.setText("연결 중...")
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            client = OpenAICompatibleClient(
                base_url=self.base_url_edit.text().strip(),
                api_key=self.api_key_edit.text(),
                model=self.model_edit.text().strip(),
            )
            models = client.list_models()
            if models:
                preview = ", ".join(models[:5])
                extra = f" 외 {len(models) - 5}개" if len(models) > 5 else ""
                self.status_label.setText(f"연결 성공 ({len(models)}개 모델): {preview}{extra}")
            else:
                self.status_label.setText(f"연결 성공 (서버가 모델 목록을 반환하지 않았습니다: {client.model})")
        except Exception as exc:
            self.status_label.setText("연결 실패: " + str(exc))
        finally:
            QApplication.restoreOverrideCursor()

    def _on_save(self) -> None:
        config = Config(
            model=self.model_edit.text().strip() or "gpt-4.1",
            base_url=self.base_url_edit.text().strip() or "https://api.openai.com/v1",
            api_key=self.api_key_edit.text(),
            temperature=self.config.temperature,
            max_tokens=self.config.max_tokens,
            max_iterations=self.iterations_spin.value(),
            workspace=self.workspace_edit.text().strip(),
            shell_auto_approve=bool(self.auto_approve_combo.currentData()),
            mcp_servers=self.config.mcp_servers,
            mcp_workspace_states=self.config.mcp_workspace_states,
            skills_dirs=self.config.skills_dirs,
        )
        if not config.base_url.startswith(("http://", "https://")):
            QMessageBox.warning(self, "설정 오류", "API 주소는 http:// 또는 https://로 시작해야 합니다.")
            return
        if config.workspace:
            path = Path(config.workspace)
            if not path.is_dir():
                answer = QMessageBox.question(
                    self, "확인", f"작업 공간이 아직 존재하지 않습니다. 생성할까요?\n{path}"
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
                try:
                    path.mkdir(parents=True, exist_ok=True)
                except OSError as exc:
                    QMessageBox.warning(self, "오류", f"디렉터리를 만들 수 없습니다: {exc}")
                    return
        self.config = config
        self.config.save()
        self.accept()

    def _cancel(self) -> None:
        self.reject()
