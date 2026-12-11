"""OpenAI 호환 Chat Completions API의 스트리밍 클라이언트.

`stream()`은 토큰 단위 TextDelta / ToolCallDelta / FinishInfo 이벤트를
생성하고, `complete()`는 이를 모아 하나의 ChatResult로 돌려준다.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterator

from ..models import ToolCall


@dataclass
class TextDelta:
    text: str


@dataclass
class ToolCallDelta:
    index: int
    id: str | None = None
    name: str | None = None
    arguments: str | None = None


@dataclass
class FinishInfo:
    reason: str | None = None
    usage: dict[str, Any] | None = None


@dataclass
class ChatResult:
    content: str
    tool_calls: list[ToolCall]
    finish_reason: str | None = None
    usage: dict[str, Any] | None = None


class LLMError(RuntimeError):
    """API 호출 실패."""


def parse_arguments(raw: str | None) -> dict[str, Any]:
    if not raw:
        return {}
    try:
        value = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return {}
    return value if isinstance(value, dict) else {}


class OpenAICompatibleClient:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        timeout: float = 300.0,
        max_retries: int = 3,
        temperature: float = 0.0,
        max_tokens: int = 8192,
    ) -> None:
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.api_key = api_key or os.environ.get("OPENAI_API_KEY", "")
        self.model = model
        self.timeout = timeout
        self.max_retries = max_retries
        self.default_temperature = temperature
        self.default_max_tokens = max_tokens
        if not self.api_key:
            raise LLMError("API 키가 없습니다. config.json의 api_key를 채우거나 OPENAI_API_KEY 환경 변수를 설정하세요.")

    # ---------------------------------------------------------------- transport

    def _url(self, path: str) -> str:
        return f"{self.base_url}{path}"

    def _headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json", "Accept": "text/event-stream, application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def _open(self, payload: dict[str, Any]) -> Any:
        last_error: Exception | None = None
        for attempt in range(self.max_retries + 1):
            try:
                data = json.dumps(payload).encode("utf-8")
                request = urllib.request.Request(
                    self._url("/chat/completions"), data=data,
                    headers=self._headers(), method="POST",
                )
                return urllib.request.urlopen(request, timeout=self.timeout)
            except urllib.error.HTTPError as exc:
                retryable = exc.code in {429, 500, 502, 503, 504} and attempt < self.max_retries
                if not retryable:
                    detail = OpenAICompatibleClient._read_error_body(exc)
                    raise LLMError(f"API 오류 (HTTP {exc.code}){detail}") from exc
                last_error = exc
                time.sleep(min(2 ** attempt, 8))
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                if attempt >= self.max_retries:
                    raise LLMError(f"API 서버에 연결할 수 없습니다: {exc}") from exc
                last_error = exc
                time.sleep(min(2 ** attempt, 8))
        raise LLMError(f"API 요청에 실패했습니다: {last_error}")

    def _iter_chunks(self, response: Any) -> Iterator[dict[str, Any]]:
        for raw_line in response:
            line = raw_line.decode("utf-8", "replace").strip()
            if not line:
                continue
            if line.startswith(":"):
                continue
            if line.startswith("data:"):
                line = line[len("data:"):].strip()
            if not line:
                continue
            if line == "[DONE]":
                return
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue

    @staticmethod
    def _read_error_body(exc: urllib.error.HTTPError) -> str:
        try:
            body = exc.read().decode("utf-8", "replace").strip()
        except Exception:
            return ""
        return f" — {body[:300]}" if body else ""

    # ------------------------------------------------------------------- stream

    def stream(
        self,
        messages: list[Any],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> Iterator[Any]:
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [message.to_api() for message in messages],
            "stream": True,
            "temperature": self.default_temperature if temperature is None else temperature,
            "max_tokens": self.default_max_tokens if max_tokens is None else max_tokens,
        }
        if tools:
            payload["tools"] = tools

        response = self._open(payload)
        try:
            content_type = response.headers.get("Content-Type", "")
            if "text/event-stream" not in content_type:
                raw = response.read().decode("utf-8", "replace")
                try:
                    chunk = json.loads(raw)
                except json.JSONDecodeError:
                    raise LLMError("API가 SSE가 아닌 형식으로 응답했고 파싱할 수 없습니다.")
                for event in self._events_from_chunk(chunk):
                    yield event
                return
            for chunk in self._iter_chunks(response):
                if chunk.get("error"):
                    raise LLMError(f"API 오류: {chunk['error']}")
                for event in self._events_from_chunk(chunk):
                    yield event
        finally:
            try:
                response.close()
            except Exception:
                pass

    def _events_from_chunk(self, chunk: dict[str, Any]) -> Iterator[Any]:
        choices = chunk.get("choices") or []
        if choices:
            choice = choices[0] or {}
            delta = choice.get("delta") or {}
            text = delta.get("content")
            if text:
                yield TextDelta(text)
            for tool_call in delta.get("tool_calls") or []:
                function = tool_call.get("function") or {}
                yield ToolCallDelta(
                    index=int(tool_call.get("index", 0)),
                    id=tool_call.get("id"),
                    name=function.get("name"),
                    arguments=function.get("arguments"),
                )
            reason = choice.get("finish_reason")
            if reason:
                yield FinishInfo(reason=reason)
        usage = chunk.get("usage")
        if usage:
            yield FinishInfo(usage=usage)

    # ---------------------------------------------------------------- complete

    def complete(
        self,
        messages: list[Any],
        tools: list[dict[str, Any]] | None = None,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> ChatResult:
        content = ""
        calls: dict[int, ToolCall] = {}
        reason: str | None = None
        usage: dict[str, Any] | None = None
        for event in self.stream(messages, tools=tools, temperature=temperature, max_tokens=max_tokens):
            if isinstance(event, TextDelta):
                content += event.text
            elif isinstance(event, ToolCallDelta):
                call = calls.setdefault(event.index, ToolCall(id="", name="", arguments=""))
                if event.id:
                    call.id = event.id
                if event.name:
                    call.name = event.name
                if event.arguments:
                    call.arguments += event.arguments
            elif isinstance(event, FinishInfo):
                if event.reason:
                    reason = event.reason
                if event.usage:
                    usage = event.usage
        return ChatResult(content=content, tool_calls=list(calls.values()), finish_reason=reason, usage=usage)

    def list_models(self) -> list[str]:
        request = urllib.request.Request(
            self._url("/models"), headers=self._headers(), method="GET",
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise LLMError(f"모델 목록 조회 실패 (HTTP {exc.code})") from exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            raise LLMError(f"모델 목록 조회 실패: {exc}") from exc
        data = payload.get("data") or []
        names = [str(item.get("id")) for item in data if isinstance(item, dict) and item.get("id")]
        return names or [self.model]
