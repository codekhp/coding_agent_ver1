"""승인 게이트를 통해 실행되는 셸 명령 도구."""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path
from typing import Any

from ..approvals import ApprovalRequest, ApprovalService
from .registry import Tool

DEFAULT_TIMEOUT = 120
MAX_OUTPUT_CHARS = 18000
# Windows에서는 새 프로세스 그룹을 만들어 중단 시 트리 전체를 정리할 수 있게 한다.
_PROCESS_GROUP_KWARGS: dict[str, Any] = (
    {"creationflags": getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)}
    if os.name == "nt"
    else {"start_new_session": True}
)
DESTRUCTIVE_PATTERNS = [
    r"\brm\s+-[^\s]*rf?\b",
    r"\b(del|erase)\s+/[fq]\b",
    r"\bformat\s+[a-z]:",
    r"\bmkfs(\.\w+)?\b",
    r"\bdd\s+if=",
    r"\bshutdown\b",
    r"\breboot\b",
    r"\bgit\s+push\b.*--force",
    r"\bgit\s+reset\s+--hard\b",
    r"\b(curl|wget)\b.*\|\s*(sh|bash|powershell|cmd)\b",
    r"\bchmod\s+-R\s+777\b",
]


class ShellTool:
    def __init__(
        self,
        workspace: Path,
        approval: ApprovalService | None = None,
        auto_approve: bool = False,
    ) -> None:
        self.workspace = workspace.resolve()
        self.approval = approval
        self.auto_approve = auto_approve

    def __call__(
        self,
        command: str,
        timeout: int = DEFAULT_TIMEOUT,
        cwd: str | None = None,
        cancel_event: Any = None,
    ) -> str:
        """셸 명령을 실행하고 stdout/stderr와 종료 코드를 반환합니다. 파괴적일 수 있는 명령은 승인이 필요합니다.

        `cancel_event`가 제공되면 실행 중에도 중단 여부를 확인할 수 있으며, 중단 시 자식 프로세스를 종료한다.
        """
        if not command.strip():
            return "오류: 명령이 비어 있습니다."
        cwd_path = self.workspace
        if cwd:
            try:
                cwd_path = (self.workspace / cwd).resolve()
                cwd_path.relative_to(self.workspace)
            except (ValueError, OSError):
                return f"오류: 작업 공간 밖의 디렉터리에서는 실행할 수 없습니다: {cwd}"
        if self.approval is not None:
            approved = self.approval.request(ApprovalRequest(command, str(cwd_path)))
            if not approved:
                return "사용자가 명령 실행을 거부했습니다."
        deadline = time.monotonic() + max(1, int(timeout))
        try:
            process = subprocess.Popen(
                command,
                shell=True,
                cwd=str(cwd_path),
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                env={**os.environ, "PYTHONUNBUFFERED": "1"},
                **_PROCESS_GROUP_KWARGS,
            )
        except OSError as exc:
            return f"오류: 명령을 실행할 수 없습니다: {exc}"

        while True:
            if cancel_event is not None and cancel_event.is_set():
                self._kill_process(process)
                return f"[중단됨] 사용자가 실행을 중단했습니다: {command}"
            try:
                process.wait(timeout=0.2)
                break
            except subprocess.TimeoutExpired:
                pass
            if time.monotonic() >= deadline:
                self._kill_process(process)
                return f"[시간 초과] 명령이 {timeout}초 안에 끝나지 않았습니다: {command}"

        try:
            stdout = process.stdout.read() or ""
            stderr = process.stderr.read() or ""
        finally:
            try:
                process.stdout.close()
                process.stderr.close()
            except Exception:
                pass
        if len(stdout) > MAX_OUTPUT_CHARS:
            stdout = stdout[:MAX_OUTPUT_CHARS] + "\n...[stdout 잘림]"
        if len(stderr) > MAX_OUTPUT_CHARS:
            stderr = stderr[:MAX_OUTPUT_CHARS] + "\n...[stderr 잘림]"
        parts = [f"종료 코드: {process.returncode}"]
        if stdout.strip():
            parts.append("--- stdout ---\n" + stdout.rstrip())
        if stderr.strip():
            parts.append("--- stderr ---\n" + stderr.rstrip())
        if not stdout.strip() and not stderr.strip():
            parts.append("(출력 없음)")
        return "\n".join(parts)

    @staticmethod
    def _kill_process(process: subprocess.Popen) -> None:
        """자식 프로세스를 종료한다. Windows에서는 프로세스 트리까지 함께 정리한다."""
        if process.poll() is not None:
            return
        try:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                    capture_output=True,
                    check=False,
                )
            else:
                process.kill()
        except OSError:
            try:
                process.kill()
            except OSError:
                pass
        try:
            process.wait(timeout=5)
        except (subprocess.TimeoutExpired, OSError):
            pass
