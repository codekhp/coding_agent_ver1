"""대화 세션 저장소: 세션당 하나의 JSON 파일."""

from __future__ import annotations

import json
import os
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ..models import Message
from ..workspace import workspace_key

_INDEX_VERSION = 1
_INDEX_NAME = "_index.json"


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class SessionSummary:
    """세션 전체를 읽지 않고 목록을 표시하기 위한 경량 메타데이터."""

    id: str
    title: str = "새 대화"
    workspace: str = ""
    created_at: str = ""
    updated_at: str = ""
    message_count: int = 0

    @classmethod
    def from_session(cls, session: "Session") -> "SessionSummary":
        return cls(
            id=session.id,
            title=session.title or "새 대화",
            workspace=session.workspace,
            created_at=session.created_at,
            updated_at=session.updated_at,
            message_count=len(session.messages),
        )

    @classmethod
    def from_dict(cls, session_id: str, data: dict[str, Any]) -> "SessionSummary | None":
        if not isinstance(data, dict):
            return None
        try:
            message_count = int(data.get("message_count", 0))
        except (TypeError, ValueError):
            message_count = 0
        return cls(
            id=session_id,
            title=str(data.get("title") or "새 대화"),
            workspace=str(data.get("workspace") or ""),
            created_at=str(data.get("created_at") or ""),
            updated_at=str(data.get("updated_at") or ""),
            message_count=max(0, message_count),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "workspace": self.workspace,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "message_count": self.message_count,
        }


@dataclass
class Session:
    id: str
    title: str = "새 대화"
    created_at: str = ""
    updated_at: str = ""
    model: str = ""
    workspace: str = ""
    messages: list[Message] = field(default_factory=list)
    title_manual: bool = False

    def __post_init__(self) -> None:
        if not self.created_at:
            self.created_at = _now()
        if not self.updated_at:
            self.updated_at = self.created_at

    def summary(self) -> SessionSummary:
        return SessionSummary.from_session(self)

    def repair_pending_tool_calls(self) -> bool:
        """응답 없이 남은 도구 호출에 자리표시자 결과를 채워 API 규칙을 지킨다.

        중단·강제 종료 등으로 어시스턴트 메시지에 도구 호출만 남고 결과 메시지가
        없는 세션이 있으면 다음 모델 호출이 거부된다. 짝이 없는 도구 호출마다
        "중단됨" 결과를 즉시 뒤에 삽입한다. 세션을 수정했으면 True를 반환한다.
        """
        patched = False
        repaired: list[Message] = []
        answered_ids = {item.tool_call_id for item in self.messages if item.role == "tool" and item.tool_call_id}
        for message in self.messages:
            repaired.append(message)
            if not message.tool_calls:
                continue
            for call in message.tool_calls:
                if call.id in answered_ids:
                    continue
                repaired.append(Message.tool_result("[중단됨] 도구 호출이 완료되지 않았습니다.", call.id, call.name))
                patched = True
        if patched:
            self.messages = repaired
        return patched

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "model": self.model,
            "workspace": self.workspace,
            "messages": [
                {
                    "role": message.role,
                    "content": message.content,
                    "tool_calls": [tool_call.__dict__ for tool_call in message.tool_calls],
                    "tool_call_id": message.tool_call_id,
                    "name": message.name,
                    "timestamp": message.timestamp,
                    "duration": message.duration,
                }
                for message in self.messages
            ],
            "title_manual": self.title_manual,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Session":
        messages = []
        for item in data.get("messages") or []:
            if not isinstance(item, dict):
                continue
            tool_calls = []
            for call in item.get("tool_calls") or []:
                if isinstance(call, dict) and call.get("id"):
                    tool_calls.append(
                        __import__("agent.models", fromlist=["ToolCall"]).ToolCall(
                            id=str(call.get("id", "")),
                            name=str(call.get("name", "")),
                            arguments=str(call.get("arguments") or ""),
                        )
                    )
            duration = item.get("duration")
            if duration is not None:
                try:
                    duration = float(duration)
                except (TypeError, ValueError):
                    duration = None
            messages.append(
                Message(
                    role=str(item.get("role", "user")),
                    content=str(item.get("content") or ""),
                    tool_calls=tool_calls,
                    tool_call_id=item.get("tool_call_id"),
                    name=item.get("name"),
                    timestamp=str(item.get("timestamp") or _now()),
                    duration=duration,
                )
            )
        return cls(
            id=str(data.get("id") or uuid.uuid4().hex),
            title=str(data.get("title") or "새 대화"),
            created_at=str(data.get("created_at") or _now()),
            updated_at=str(data.get("updated_at") or _now()),
            model=str(data.get("model") or ""),
            workspace=str(data.get("workspace") or ""),
            messages=messages,
            title_manual=bool(data.get("title_manual", False)),
        )


class SessionStore:
    def __init__(self, root: Path) -> None:
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._summaries: dict[str, SessionSummary] | None = None

    def _path(self, session_id: str) -> Path:
        return self.root / f"{session_id}.json"

    @property
    def _index_path(self) -> Path:
        return self.root / _INDEX_NAME

    def _session_file_ids(self) -> set[str]:
        return {
            path.stem
            for path in self.root.glob("*.json")
            if path.name != _INDEX_NAME
        }

    def _load_index(self) -> dict[str, SessionSummary] | None:
        path = self._index_path
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict) or data.get("version") != _INDEX_VERSION:
            return None
        entries = data.get("sessions")
        if not isinstance(entries, dict):
            return None
        summaries: dict[str, SessionSummary] = {}
        for session_id, entry in entries.items():
            summary = SessionSummary.from_dict(str(session_id), entry)
            if summary is not None:
                summaries[summary.id] = summary
        return summaries

    def _write_index(self) -> None:
        if self._summaries is None:
            return
        payload = {
            "version": _INDEX_VERSION,
            "sessions": {
                session_id: summary.to_dict()
                for session_id, summary in self._summaries.items()
            },
        }
        target = self._index_path
        tmp = target.with_suffix(".tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, target)

    def _rebuild_index(self) -> dict[str, SessionSummary]:
        summaries: dict[str, SessionSummary] = {}
        for session_id in sorted(self._session_file_ids()):
            session = self.load(session_id)
            if session is not None:
                summaries[session.id] = session.summary()
        self._summaries = summaries
        self._write_index()
        return summaries

    def _ensure_index(self) -> dict[str, SessionSummary]:
        if self._summaries is None:
            self._summaries = self._load_index()
        if self._summaries is None:
            return self._rebuild_index()
        if set(self._summaries) != self._session_file_ids():
            return self._rebuild_index()
        return self._summaries

    def create(self, model: str = "", workspace: str = "", title: str = "") -> Session:
        session_id = uuid.uuid4().hex
        session = Session(
            id=session_id,
            title=title or "새 대화",
            model=model,
            workspace=workspace,
        )
        self.save(session)
        return session

    def save(self, session: Session) -> None:
        with self._lock:
            session.updated_at = _now()
            target = self._path(session.id)
            tmp = target.with_suffix(".tmp")
            tmp.write_text(
                json.dumps(session.to_dict(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            os.replace(tmp, target)
            self._ensure_index()
            self._summaries[session.id] = session.summary()
            self._write_index()

    def load(self, session_id: str) -> Session | None:
        if session_id == Path(_INDEX_NAME).stem:
            return None
        path = self._path(session_id)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        return Session.from_dict(data)

    def summaries(self, workspace: str | None = None) -> list[SessionSummary]:
        with self._lock:
            summaries = list(self._ensure_index().values())
        if workspace is not None:
            key = workspace_key(workspace)
            summaries = [
                summary for summary in summaries
                if workspace_key(summary.workspace) == key
            ]
        summaries.sort(key=lambda item: item.updated_at, reverse=True)
        return summaries

    def list(self, workspace: str | None = None) -> list[Session]:
        sessions: list[Session] = []
        for summary in self.summaries(workspace):
            session = self.load(summary.id)
            if session is not None:
                sessions.append(session)
        return sessions

    def delete(self, session_id: str) -> bool:
        with self._lock:
            path = self._path(session_id)
            try:
                path.unlink()
            except OSError:
                return False
            if self._summaries is not None:
                self._summaries.pop(session_id, None)
                self._write_index()
            return True

    def rename(self, session_id: str, title: str) -> bool:
        session = self.load(session_id)
        if session is None:
            return False
        session.title = title.strip() or "새 대화"
        session.title_manual = True
        self.save(session)
        return True

    def auto_title(self, session: Session) -> None:
        if session.title_manual:
            return
        if not session.title or session.title == "새 대화":
            for message in session.messages:
                if message.role == "user" and message.content.strip():
                    first = " ".join(message.content.split())
                    session.title = first[:60] + ("..." if len(first) > 60 else "")
                    break
            self.save(session)
