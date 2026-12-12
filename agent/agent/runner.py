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

            turn_start = len(session.messages)
            assistant_message = Message.assistant(text, list(calls.values()))

            def trim_pending_tool_calls() -> None:
                """중단 시 결과가 없는 도구 호출만 잘라낸다.

                이번 턴에서 이미 완료된 도구 호출과 결과 메시지는 세션에 그대로
                남기고, 응답이 없는 호출(과 아직 실행되지 않은 호출)만 제거한다.
                텍스트도 호출도 남지 않으면 빈 어시스턴트 메시지 자체를 지운다.
                """
                answered_ids = {
                    message.tool_call_id
                    for message in session.messages[turn_start + 1:]
                    if message.role == "tool" and message.tool_call_id
                }
                kept_calls = [
                    call
                    for call in assistant_message.tool_calls
                    if call.id and call.id in answered_ids
                ]
                assistant_message.tool_calls = kept_calls
                if not kept_calls and not assistant_message.content.strip():
                    del session.messages[turn_start:]
                    del messages[1 + turn_start:]
                if self.store is not None:
                    self.store.save(session)

            session.messages.append(assistant_message)
            messages.append(assistant_message)
            if self.store is not None:
                self.store.save(session)
            self.assistant_complete.emit()

            active_calls = [call for call in calls.values() if call.name]
            if not active_calls:
                break

            if self._stop:
                trim_pending_tool_calls()
                for call in active_calls:
                    self.tool_cancelled.emit(call.id, 0.0)
                break

            for call in active_calls:
                if self._stop:
                    trim_pending_tool_calls()
                    self.tool_cancelled.emit(call.id, 0.0)
                    break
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
                if result.startswith("[중단됨]"):
                    self._stop = True
                    trim_pending_tool_calls()
                    self.tool_cancelled.emit(call.id, duration)
                    break
                result_message = Message.tool_result(result, call.id, call.name, duration=duration)
                session.messages.append(result_message)
                messages.append(result_message)
                if self.store is not None:
                    self.store.save(session)
                self.tool_finished.emit(call.id, result, is_error, duration)

        self.finished.emit()
