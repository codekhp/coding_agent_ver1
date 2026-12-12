"""LLM API 및 세션 저장에 공통으로 쓰이는 메시지 모델."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

Role = Literal["system", "user", "assistant", "tool"]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str = "{}"

    def to_api(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "type": "function",
            "function": {"name": self.name, "arguments": self.arguments},
        }

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "ToolCall":
        function = data.get("function") or {}
        return cls(
            id=str(data.get("id", "")),
            name=str(function.get("name", "")),
            arguments=str(function.get("arguments") or ""),
        )


@dataclass
class Message:
    role: Role
    content: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    tool_call_id: str | None = None
    name: str | None = None
    timestamp: str = ""
    duration: float | None = None

    def to_api(self) -> dict[str, Any]:
        if self.role == "assistant":
            data: dict[str, Any] = {"role": "assistant"}
            if self.content:
                data["content"] = self.content
            if self.tool_calls:
                data["tool_calls"] = [call.to_api() for call in self.tool_calls]
            return data
        if self.role == "tool":
            return {
                "role": "tool",
                "tool_call_id": self.tool_call_id or "",
                "name": self.name or "",
                "content": self.content,
            }
        return {"role": self.role, "content": self.content}

    @classmethod
    def from_api(cls, data: dict[str, Any]) -> "Message":
        calls = [
            ToolCall.from_api(call)
            for call in (data.get("tool_calls") or [])
            if isinstance(call, dict)
        ]
        return cls(
            role=str(data.get("role", "user")),
            content=str(data.get("content") or ""),
            tool_calls=calls,
            tool_call_id=data.get("tool_call_id"),
            name=data.get("name"),
            timestamp=_now(),
        )

    @staticmethod
    def system(text: str) -> "Message":
        return Message(role="system", content=text, timestamp=_now())

    @staticmethod
    def user(text: str) -> "Message":
        return Message(role="user", content=text, timestamp=_now())

    @staticmethod
    def assistant(content: str = "", tool_calls: list[ToolCall] | None = None) -> "Message":
        return Message(role="assistant", content=content, tool_calls=tool_calls or [], timestamp=_now())

    @staticmethod
    def tool_result(
        content: str,
        call_id: str,
        name: str = "",
        duration: float | None = None,
    ) -> "Message":
        return Message(
            role="tool",
            content=content,
            tool_call_id=call_id,
            name=name,
            timestamp=_now(),
            duration=duration,
        )
