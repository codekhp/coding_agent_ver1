"""도구 정의 및 레지스트리."""
from __future__ import annotations

import inspect
import json
import threading
from dataclasses import dataclass
from typing import Any, Callable

DEFAULT_MAX_RESULT_CHARS = 24000


@dataclass
class Tool:
    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., str]


class UnknownToolError(RuntimeError):
    pass


class ToolRegistry:
    def __init__(self, max_result_chars: int = DEFAULT_MAX_RESULT_CHARS) -> None:
        self._tools: dict[str, Tool] = {}
        self.max_result_chars = max_result_chars

    def register(self, tool: Tool) -> None:
        if tool.name in self._tools:
            raise ValueError(f"이미 등록된 도구 이름입니다: {tool.name}")
        self._tools[tool.name] = tool

    def supports_cancellation(self, name: str) -> bool:
        """도구가 취소 이벤트를 받는지 여부를 반환한다."""
        tool = self._tools.get(name)
        if tool is None:
            return False
        try:
            parameters = inspect.signature(tool.handler).parameters
        except (TypeError, ValueError):
            return False
        return "cancel_event" in parameters

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def unregister(self, name: str) -> bool:
        return self._tools.pop(name, None) is not None

    def names(self) -> list[str]:
        return sorted(self._tools)

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description,
                    "parameters": tool.parameters,
                },
            }
            for tool in list(self._tools.values())
        ]

    def __len__(self) -> int:
        return len(self._tools)

    def call(
        self,
        name: str,
        arguments: str | dict[str, Any] | None = None,
        cancel_event: Any = None,
    ) -> str:
        tool = self._tools.get(name)
        if tool is None:
            raise UnknownToolError(f"등록되지 않은 도구: {name}")
        if isinstance(arguments, str):
            try:
                args = json.loads(arguments) if arguments.strip() else {}
            except json.JSONDecodeError as exc:
                raise UnknownToolError(f"도구 인자를 JSON으로 해석할 수 없습니다: {name}") from exc
        elif isinstance(arguments, dict):
            args = arguments
        else:
            args = {}
        if not isinstance(args, dict):
            raise UnknownToolError(f"도구 인자는 객체여야 합니다: {name}")
        if cancel_event is not None and self.supports_cancellation(name):
            return self._run_handler(tool, name, {**args, "cancel_event": cancel_event})
        if cancel_event is not None:
            return self._call_with_cancellation_fallback(tool, name, args, cancel_event)
        return self._run_handler(tool, name, args)

    def _run_handler(self, tool: Tool, name: str, args: dict[str, Any]) -> str:
        try:
            result = tool.handler(**args)
        except TypeError as exc:
            raise UnknownToolError(f"{name} 인자 오류: {exc}") from exc
        except Exception as exc:
            return f"도구 실행 중 오류: {type(exc).__name__}: {exc}"
        if result is None:
            return ""
        text = result if isinstance(result, str) else json.dumps(result, ensure_ascii=False)
        if len(text) > self.max_result_chars:
            text = text[: self.max_result_chars] + "\n...[결과가 잘렸습니다]"
        return text

    def _call_with_cancellation_fallback(
        self, tool: Tool, name: str, args: dict[str, Any], cancel_event: Any
    ) -> str:
        """취소 이벤트를 받지 않는 도구를 데몬 스레드에서 실행해 중단을 즉시 반영한다.

        취소되면 스레드는 백그라운드에서 계속되지만 결과는 버려지고 호출 측은
        바로 반환하므로, 도구 실행 대기 상태에서 중단 버튼이 즉시 동작한다.
        """
        box: dict[str, Any] = {}

        def target() -> None:
            try:
                box["result"] = self._run_handler(tool, name, args)
            except Exception as exc:
                box["error"] = exc

        thread = threading.Thread(target=target, name=f"tool-{name}", daemon=True)
        thread.start()
        while thread.is_alive():
            thread.join(0.05)
            if cancel_event.is_set():
                return "[중단됨] 사용자가 실행을 중단했습니다."
        if "error" in box:
            raise box["error"]
        return box.get("result", "")
