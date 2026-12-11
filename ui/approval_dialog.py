"""명령 실행 승인 다이얼로그."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QPlainTextEdit,
    QVBoxLayout,
)

from agent.approvals import ApprovalRequest


class ApprovalDialog(QDialog):
    def __init__(self, request: ApprovalRequest, parent=None) -> None:
        super().__init__(parent)
        self.approved = False
        self.remember = False
        self.setWindowTitle("명령 실행 승인")
        self.setModal(True)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        warning = QLabel("아래 명령이 사용자 권한으로 실행됩니다. 내용을 확인하고 승인 여부를 선택하세요.")
        warning.setWordWrap(True)
        layout.addWidget(warning)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.addRow("작업 디렉터리", QLabel(request.cwd or "(작업 공간)"))
        layout.addLayout(form)

        self.command_edit = QPlainTextEdit()
        self.command_edit.setReadOnly(True)
        self.command_edit.setPlainText(request.command)
        layout.addWidget(self.command_edit)

        self.remember_check = QCheckBox("이 명령을 항상 허용 (이 세션 동안)")
        layout.addWidget(self.remember_check)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Cancel | QDialogButtonBox.StandardButton.Ok
        )
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("거부")
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText("승인")
        buttons.accepted.connect(self._on_accept)
        buttons.rejected.connect(lambda: setattr(self, "approved", False))
        layout.addWidget(buttons)

        self.setMinimumWidth(640)

    def _on_accept(self) -> None:
        self.approved = True
        self.remember = self.remember_check.isChecked()
        self.accept()
