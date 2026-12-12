"""Streamable HTTP MCP 클라이언트."""
from __future__ import annotations

import json
import threading
import urllib.error
import urllib.request
from typing import Any

from .client import DEFAULT_REQUEST_TIMEOUT, DEFAULT_STARTUP_TIMEOUT, MCPError, MCPResource, format_tool_result

HTTP_PROTOCOL_VERSION = "2025-03-26"
CLIENT_NAME = "CodingAgent"
CLIENT_VERSION = "0.1.0"


class StreamableHTTPMCPClient:
    """하나의 Streamable HTTP MCP 서버와 HTTP로 통신한다."""

    def __init__(
        self,
        url: str,
        headers: dict[str, str] | None = None,
        startup_timeout: float = DEFAULT_STARTUP_TIMEOUT,
        request_timeout: float = DEFAULT_REQUEST_TIMEOUT,
    ) -> None:
        self.url = str(url)
        self.command = self.url
        self.args: list[str] = []
        self.env: dict[str, str] = {}
        self.cwd = None
        self.headers = {str(k): str(v) for k, v in (headers or {}).items()}
        self.startup_timeout = float(startup_timeout)
        self.request_timeout = float(request_timeout)
        self.server_info: dict[str, Any] = {}
        self.capabilities: dict[str, Any] = {}
        self.protocol_version = HTTP_PROTOCOL_VERSION
        self.tools: list[dict[str, Any]] = []
        self.tools_dirty = False
        self.resources: list[MCPResource] = []
        self.prompts: list[dict[str, Any]] = []
        self.closed = False
        self._started = False
        self._negotiated = False
        self._session_id: str | None = None
        self._next_id = 0
        self._lock = threading.RLock()

    def start(self) -> None:
        if self._started and not self.closed:
            return
        self.closed = False
        init_result = self.request(
            "initialize",
            {
                "protocolVersion": HTTP_PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
            },
            timeout=self.startup_timeout,
        )
        if not isinstance(init_result, dict):
            raise MCPError("초기화 응답이 객체가 아닙니다.")
        self.server_info = init_result.get("serverInfo") or {}
        self.capabilities = init_result.get("capabilities") or {}
        self.protocol_version = str(init_result.get("protocolVersion") or HTTP_PROTOCOL_VERSION)
        self._negotiated = True
        self._notify("notifications/initialized", {}, timeout=self.startup_timeout)
        self._started = True
        self.tools = self._fetch_all_tools(timeout=self.startup_timeout)

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self._started = False
        session_id = self._session_id
        self._session_id = None
        if session_id:
            try:
                self._send_delete(session_id)
            except Exception:
                pass

    def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        timeout: float = DEFAULT_REQUEST_TIMEOUT,
        cancel_event: threading.Event | None = None,
    ) -> Any:
        if self.closed:
            raise MCPError("서버가 종료되었습니다.")
        if cancel_event is not None and cancel_event.is_set():
            raise MCPError("[중단됨] 사용자가 실행을 중단했습니다.")
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
        payload = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}}
        status, headers, body = self._post(payload, timeout=timeout)
        if cancel_event is not None and cancel_event.is_set():
            raise MCPError("[중단됨] 사용자가 실행을 중단했습니다.")
        messages = self._parse_body(body, headers)
        self._dispatch_incoming(messages)
        if status == 202:
            raise MCPError(f"응답 없음(202): {method}")
        response = next((m for m in messages if m.get("id") == request_id), None)
        if response is None:
            if status >= 400:
                raise MCPError(f"HTTP {status}: {self._error_text(body)}")
            raise MCPError(f"응답에서 결과를 찾을 수 없음: {method}")
        if response.get("error"):
            error = response["error"]
            raise MCPError(f"{method} 실패: {error.get('message', error)}")
        return response.get("result")

    def refresh_tools(self) -> list[dict[str, Any]]:
        self.tools = self._fetch_all_tools(timeout=self.request_timeout)
        self.tools_dirty = False
        return self.tools

    def list_resources(self) -> list[MCPResource]:
        try:
            result = self.request("resources/list", {}, timeout=DEFAULT_REQUEST_TIMEOUT)
        except MCPError:
            return []
        resources: list[MCPResource] = []
        for item in (result or {}).get("resources") or []:
            if isinstance(item, dict) and item.get("uri"):
                resources.append(
                    MCPResource(
                        uri=str(item["uri"]),
                        name=str(item.get("name") or item["uri"]),
                        mime_type=item.get("mimeType"),
                    )
                )
        return resources

    def list_prompts(self) -> list[dict[str, Any]]:
        try:
            result = self.request("prompts/list", {}, timeout=DEFAULT_REQUEST_TIMEOUT)
        except MCPError:
            return []
        return [item for item in (result or {}).get("prompts") or [] if isinstance(item, dict)]

    def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        timeout: float = 300.0,
        cancel_event: threading.Event | None = None,
    ) -> str:
        result = self.request(
            "tools/call",
            {"name": name, "arguments": arguments},
            timeout=timeout,
            cancel_event=cancel_event,
        )
        return format_tool_result(result)

    def _notify(self, method: str, params: dict[str, Any], timeout: float) -> None:
        payload = {"jsonrpc": "2.0", "method": method, "params": params or {}}
        status, headers, body = self._post(payload, timeout=timeout)
        messages = self._parse_body(body, headers) if body else []
        self._dispatch_incoming(messages)
        if status >= 400:
            raise MCPError(f"HTTP {status}: {self._error_text(body)}")

    def _post(self, payload: dict[str, Any], timeout: float) -> tuple[int, Any, bytes]:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        request = urllib.request.Request(
            self.url,
            data=data,
            headers=self._headers(),
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                self._capture_session(response.headers)
                return response.status, response.headers, response.read()
        except urllib.error.HTTPError as exc:
            self._capture_session(exc.headers)
            try:
                body = exc.read()
            except Exception:
                body = b""
            return exc.code, exc.headers, body
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            raise MCPError(f"HTTP 요청 실패 ({self.url}): {exc}") from exc

    def _send_delete(self, session_id: str) -> None:
        headers = {"Mcp-Session-Id": session_id, **self.headers}
        request = urllib.request.Request(self.url, headers=headers, method="DELETE")
        with urllib.request.urlopen(request, timeout=2) as response:
            response.read()

    def _headers(self) -> dict[str, str]:
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
            "User-Agent": f"{CLIENT_NAME}/{CLIENT_VERSION}",
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        if self._negotiated:
            headers["MCP-Protocol-Version"] = self.protocol_version
        headers.update(self.headers)
        return headers

    def _capture_session(self, headers: Any) -> None:
        if headers is None:
            return
        value = None
        try:
            value = headers.get("Mcp-Session-Id")
        except Exception:
            value = None
        if not value:
            try:
                for key, item in headers.items():
                    if str(key).lower() == "mcp-session-id":
                        value = item
                        break
            except Exception:
                value = None
        if value:
            self._session_id = str(value)

    def _parse_body(self, body: bytes, headers: Any) -> list[dict[str, Any]]:
        if not body:
            return []
        content_type = ""
        if headers is not None:
            try:
                content_type = str(headers.get("Content-Type") or "").lower()
            except Exception:
                content_type = ""
        text = body.decode("utf-8", "replace")
        if "text/event-stream" in content_type or "data:" in text:
            return self._parse_sse(text)
        stripped = text.strip()
        if not stripped:
            return []
        try:
            data = json.loads(stripped)
        except json.JSONDecodeError as exc:
            raise MCPError(f"JSON 응답이 아님: {text[:200]}") from exc
        if isinstance(data, list):
            return [item for item in data if isinstance(item, dict)]
        if isinstance(data, dict):
            return [data]
        return []

    def _parse_sse(self, text: str) -> list[dict[str, Any]]:
        messages: list[dict[str, Any]] = []
        data_lines: list[str] = []

        def flush() -> None:
            if not data_lines:
                return
            payload = "\n".join(data_lines).strip()
            data_lines.clear()
            if not payload or payload == "[DONE]":
                return
            try:
                parsed = json.loads(payload)
            except json.JSONDecodeError:
                return
            if isinstance(parsed, dict):
                messages.append(parsed)
            elif isinstance(parsed, list):
                messages.extend(item for item in parsed if isinstance(item, dict))

        for raw_line in text.splitlines():
            line = raw_line.rstrip("\r")
            if line == "":
                flush()
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        flush()
        return messages

    def _dispatch_incoming(self, messages: list[dict[str, Any]]) -> None:
        for message in messages:
            if message.get("method") == "notifications/tools/list_changed":
                self.tools_dirty = True

    def _fetch_all_tools(self, timeout: float | None = None) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {}
            if cursor:
                params["cursor"] = cursor
            result = self.request("tools/list", params, timeout=timeout or self.startup_timeout)
            if not isinstance(result, dict):
                break
            page = result.get("tools") or []
            if isinstance(page, list):
                tools.extend(item for item in page if isinstance(item, dict))
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    @staticmethod
    def _error_text(body: bytes) -> str:
        text = body.decode("utf-8", "replace").strip()
        return text[:500] if text else "빈 응답"
