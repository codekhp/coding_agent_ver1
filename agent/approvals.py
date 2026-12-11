"""위험할 수 있는 작업(셸 명령 등)에 대한 실행 승인 게이트.

워커 스레드에서 ApprovalService.request()를 호출하면 UI 핸들러가 다이얼로그를 띄우고,
사용자가 승인/거절하면 respond()로 결과를 되돌려준다.
"""
from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from typing import Callable


@dataclass
class ApprovalRequest:
    command: str
    cwd: str = ""


class ApprovalService:
    def __init__(
        self,
        handler: Callable[[str, ApprovalRequest], None] | None = None,
        timeout: float = 30.0,
        auto_approve: bool = False,
    ) -> None:
        self._handler = handler
        self._timeout = timeout
        self._auto_approve = auto_approve
        self._lock = threading.RLock()
        self._pending: dict[str, tuple[ApprovalRequest, threading.Event, dict]] = {}
        self._always: set[str] = set()

    def set_handler(self, handler: Callable[[str, ApprovalRequest], None] | None) -> None:
        self._handler = handler

    def set_auto_approve(self, enabled: bool) -> None:
        self._auto_approve = enabled
        if enabled:
            with self._lock:
                tokens = list(self._pending)
            for token in tokens:
                self.respond(token, True)

    @property
    def always_allowed(self) -> set[str]:
        with self._lock:
            return set(self._always)

    def request(self, request: ApprovalRequest) -> bool:
        if self._auto_approve:
            return True
        with self._lock:
            if request.command in self._always:
                return True
            event = threading.Event()
            token = uuid.uuid4().hex
            self._pending[token] = (request, event, {"approved": False})
        try:
            if self._handler is not None:
                self._handler(token, request)
        except Exception:
            pass
        event.wait(self._timeout)
        with self._lock:
            entry = self._pending.pop(token, None)
        if entry is None:
            return False
        return bool(entry[2]["approved"])

    def respond(self, token: str, approved: bool, remember: bool = False) -> None:
        with self._lock:
            entry = self._pending.get(token)
            if entry is None:
                return
            entry[2]["approved"] = bool(approved)
            if approved and remember:
                self._always.add(entry[0].command)
        entry[1].set()

    def cancel_all(self) -> None:
        with self._lock:
            tokens = list(self._pending)
        for token in tokens:
            self.respond(token, False)
