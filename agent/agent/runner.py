"""에이전트 실행 루프(도구 호출 반복)."""
from __future__ import annotations

import logging
import threading
import time
from typing import Any

from PyQt6.QtCore import QObject, pyqtSignal

from ..approvals import ApprovalService
from ..llm import FinishInfo, TextDelta, ToolCallDelta
from ..models import Message, ToolCall
from ..sessions.store import Session, SessionStore
from ..tools.registry import ToolRegistry, UnknownToolError

log = logging.getLogger(__name__)


class AgentRunner(QObject):
    """채팅 한 턴을 처리하는 워커 객체.

    QThread로 이동시켜 실행한다. 루프는 다음 흐름으로 동작한다:
    LLM 호출 -> (도구 호출이 있으면) 도구 실행 -> 결과 전달 -> 다음 LLM 호출
    """

    text_delta = pyqtSignal(str)
    assistant_complete = pyqtSignal()
    tool_started = pyqtSignal(str, str, str)
    tool_finished = pyqtSignal(str, str, bool, float)
    tool_cancelled = pyqtSignal(str, float)
    error = pyqtSignal(str)
    finished = pyqtSignal()

    def __init__(
        self,
        client: Any,
        registry: ToolRegistry,
        approval: ApprovalService | None = None,
        store: SessionStore | None = None,
        max_iterations: int = 1000000,
        system_prompt: str = "",
        session: Session | None = None,
    ) -> None:
        super().__init__()
        self.client = client
        self.registry = registry
        self.approval = approval
        self.store = store
        self.max_iterations = max(1, int(max_iterations))
        self.system_prompt = system_prompt
        self.session = session
        self._stop = False
        self._cancel_event = threading.Event()

    def start(self) -> None:
        """QThread.started에 연결해 워커 스레드에서 실행을 시작한다."""
        self._stop = False
        self._cancel_event.clear()
        if self.session is None:
            self.error.emit("세션이 지정되지 않았습니다.")
            self.finished.emit()
            return
        self.run(self.session)

    def request_stop(self) -> None:
        self._stop = True
        self._cancel_event.set()
        if self.approval is not None:
            self.approval.cancel_all()

    def run(self, session: Session) -> None:
        session.repair_pending_tool_calls()
        messages: list[Message] = [Message.system(self.system_prompt)] + list(session.messages)
        for _ in range(self.max_iterations):
            if self._stop:
                break
            text = ""
            calls: dict[int, ToolCall] = {}
            try:
                for event in self.client.stream(messages, tools=self.registry.schemas()):
                    if isinstance(event, TextDelta):
                        text += event.text
                        self.text_delta.emit(event.text)
                    elif isinstance(event, ToolCallDelta):
                        call = calls.setdefault(event.index, ToolCall(id="", name="", arguments=""))
                        if event.id:
                            call.id = event.id
                        if event.name:
                            call.name = event.name
                        if event.arguments:
                            call.arguments += event.arguments
                    elif isinstance(event, FinishInfo):
                        continue
            except Exception as exc:
                message = f"모델 호출 중 오류가 발생했습니다: {type(exc).__name__}: {exc}"
                log.exception("agent loop error")
                if text:
                    session.messages.append(Message.assistant(text))
                    if self.store is not None:
                        self.store.save(session)
                self.error.emit(message)
                self.finished.emit()
                return

            assistant_message = Message.assistant(text, list(calls.values()))
            session.messages.append(assistant_message)
            messages.append(assistant_message)
            if self.store is not None:
                self.store.save(session)
            self.assistant_complete.emit()

            active_calls = [call for call in calls.values() if call.name]
            if not active_calls:
                break

            if self._stop:
                for call in calls.values():
                    result_message = Message.tool_result(
                        "[중단됨] 사용자가 실행을 중단했습니다.", call.id, call.name
                    )
                    session.messages.append(result_message)
                    messages.append(result_message)
                    if self.store is not None:
                        self.store.save(session)
                break

            for call in active_calls:
                if self._stop:
                    result_message = Message.tool_result(
                        "[중단됨] 사용자가 실행을 중단했습니다.", call.id, call.name
                    )
                    session.messages.append(result_message)
                    messages.append(result_message)
                    if self.store is not None:
                        self.store.save(session)
                    continue
                self.tool_started.emit(call.id, call.name, call.arguments)
                started_at = time.perf_counter()
                try:
                    result = self.registry.call(call.name, call.arguments, cancel_event=self._cancel_event)
                    is_error = result.startswith(("오류:", "도구 실행 중 오류:", "[시간 초과]", "[중단됨]"))
                except UnknownToolError as exc:
                    result = f"오류: {exc}"
                    is_error = True
                except Exception as exc:  # 예기치 못한 도구 오류도 루프를 멈추지 않는다.
                    result = f"도구 실행 중 오류: {type(exc).__name__}: {exc}"
                    is_error = True
                duration = time.perf_counter() - started_at
                result_message = Message.tool_result(result, call.id, call.name)
                session.messages.append(result_message)
                messages.append(result_message)
                if self.store is not None:
                    self.store.save(session)
                if result.startswith("[중단됨]"):
                    self.tool_cancelled.emit(call.id, duration)
                else:
                    self.tool_finished.emit(call.id, result, is_error, duration)

        self.finished.emit()
