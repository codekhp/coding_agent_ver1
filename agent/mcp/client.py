"""MCP(Model Context Protocol) 서버와 stdio로 통신하는 최소 클라이언트.

프로토콜: 줄바꿈으로 구분된 JSON-RPC 2.0 메시지.
지원 메서드: initialize, notifications/initialized, tools/list, tools/call,
ping, resources/list (조회만), prompts/list (조회만).
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
CLIENT_NAME = "CodingAgent"
CLIENT_VERSION = "0.1.0"
DEFAULT_REQUEST_TIMEOUT = 30.0
DEFAULT_STARTUP_TIMEOUT = 60.0


class MCPError(RuntimeError):
    pass


@dataclass
class MCPResource:
    uri: str
    name: str
    mime_type: str | None = None


class MCPClient:
    """하나의 MCP stdio 서버 프로세스를 관리하는 클라이언트."""

    def __init__(
        self,
        command: str,
        args: list[str] | None = None,
        env: dict[str, str] | None = None,
        cwd: str | Path | None = None,
        startup_timeout: float = DEFAULT_STARTUP_TIMEOUT,
    ) -> None:
        self.command = command
        self.args = list(args or [])
        self.env = dict(env or {})
        self.cwd = cwd
        self.startup_timeout = startup_timeout
        self._proc: subprocess.Popen | None = None
        self._lock = threading.RLock()
        self._pending: dict[int, tuple[threading.Event, dict[str, Any]]] = {}
        self._next_id = 0
        self._reader: threading.Thread | None = None
        self._log_file = None
        self.server_info: dict[str, Any] = {}
        self.capabilities: dict[str, Any] = {}
        self.protocol_version: str | None = None
        self.tools: list[dict[str, Any]] = []
        self.tools_dirty = False
        self.resources: list[MCPResource] = []
        self.prompts: list[dict[str, Any]] = []
        self.closed = False

    # ------------------------------------------------------------- lifecycle

    def start(self) -> None:
        if self._proc is not None:
            return
        env = {**os.environ, **self.env}
        try:
            self._log_file = open(
                f"logs/mcp_{self._safe_name()}.log", "a", encoding="utf-8", errors="replace"
            )
        except OSError:
            self._log_file = None
        try:
            self._proc = subprocess.Popen(
                [self.command, *self.args],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=self._log_file or subprocess.DEVNULL,
                cwd=str(self.cwd) if self.cwd else None,
                env=env,
                bufsize=0,
            )
        except (OSError, ValueError) as exc:
            raise MCPError(f"프로세스를 시작할 수 없습니다 ({self.command}): {exc}") from exc

        self._reader = threading.Thread(target=self._read_loop, name=f"mcp-{self._safe_name()}", daemon=True)
        self._reader.start()

        init_result = self.request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
            },
            timeout=self.startup_timeout,
        )
        if not isinstance(init_result, dict):
            raise MCPError("초기화 응답이 객체가 아닙니다.")
        self.server_info = init_result.get("serverInfo") or {}
        self.capabilities = init_result.get("capabilities") or {}
        self.protocol_version = init_result.get("protocolVersion") or PROTOCOL_VERSION
        self._notify("notifications/initialized", {})
        self.tools = self._fetch_all_tools()

    def close(self) -> None:
        self.closed = True
        if self._proc is not None and self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=5)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        if self._proc is not None:
            for stream in (self._proc.stdin, self._proc.stdout):
                try:
                    if stream:
                        stream.close()
                except Exception:
                    pass
        self._proc = None
        if self._log_file:
            try:
                self._log_file.close()
            except Exception:
                pass
            self._log_file = None

    # ---------------------------------------------------------------- framing

    def _safe_name(self) -> str:
        return "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in self.command)[:40] or "server"

    def _send(self, message: dict[str, Any]) -> None:
        if self._proc is None or self._proc.stdin is None:
            raise MCPError("서버 프로세스가 실행 중이 아닙니다.")
        payload = json.dumps(message, ensure_ascii=False).encode("utf-8")
        try:
            self._proc.stdin.write(payload + b"\n")
            self._proc.stdin.flush()
        except (BrokenPipeError, OSError) as exc:
            raise MCPError(f"서버로 메시지를 보낼 수 없습니다: {exc}") from exc

    def _notify(self, method: str, params: dict[str, Any]) -> None:
        self._send({"jsonrpc": "2.0", "method": method, "params": params})

    @staticmethod
    def _wait_for_response(
        event: threading.Event,
        timeout: float,
        cancel_event: threading.Event | None,
        method: str,
    ) -> bool:
        """응답을 기다리되 취소 이벤트가 오면 즉시 중단한다. 시간 초과 시 False."""
        deadline = time.monotonic() + timeout
        while True:
            if event.wait(0.05):
                return True
            if cancel_event is not None and cancel_event.is_set():
                raise MCPError("[중단됨] 사용자가 실행을 중단했습니다.")
            if time.monotonic() >= deadline:
                return False

    def request(
        self,
        method: str,
        params: dict[str, Any] | None = None,
        timeout: float = DEFAULT_REQUEST_TIMEOUT,
        cancel_event: threading.Event | None = None,
    ) -> Any:
        with self._lock:
            self._next_id += 1
            request_id = self._next_id
            event = threading.Event()
            self._pending[request_id] = (event, {})
        try:
            self._send({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}})
        except MCPError:
            with self._lock:
                self._pending.pop(request_id, None)
            raise
        try:
            arrived = self._wait_for_response(event, timeout, cancel_event, method)
        except MCPError:
            with self._lock:
                self._pending.pop(request_id, None)
            raise
        if not arrived:
            with self._lock:
                self._pending.pop(request_id, None)
            raise MCPError(f"응답 시간 초과: {method}")
        with self._lock:
            response = self._pending.pop(request_id, None)
        payload = response[1] if response else {}
        if payload.get("error"):
            error = payload["error"]
            raise MCPError(f"{method} 실패: {error.get('message', error)}")
        return payload.get("result")

    def _dispatch(self, message: dict[str, Any]) -> None:
        request_id = message.get("id")
        if "method" in message and request_id is not None:
            self._handle_server_request(message)
            return
        if request_id is None:
            self._handle_notification(message)
            return
        with self._lock:
            entry = self._pending.get(request_id)
        if entry is None:
            return
        event, holder = entry
        if "error" in message:
            holder["error"] = message["error"]
        else:
            holder["result"] = message.get("result")
        event.set()

    def _handle_server_request(self, message: dict[str, Any]) -> None:
        method = message.get("method", "")
        try:
            if method == "ping":
                result: Any = {}
            elif method == "roots/list":
                result = {"roots": []}
            else:
                self._send(
                    {
                        "jsonrpc": "2.0",
                        "id": message.get("id"),
                        "error": {"code": -32601, "message": f"지원하지 않는 메서드: {method}"},
                    }
                )
                return
            self._send({"jsonrpc": "2.0", "id": message.get("id"), "result": result})
        except MCPError:
            pass

    def _handle_notification(self, message: dict[str, Any]) -> None:
        method = message.get("method", "")
        params = message.get("params") or {}
        if method == "notifications/message":
            level = params.get("level", "info")
            data = params.get("data")
            if data is not None:
                self._log(f"[server:{level}] {data}")
        elif method == "notifications/tools/list_changed":
            self.tools_dirty = True
            self._log("서버가 도구 목록 변경을 알렸습니다. 다음 동기화 때 반영합니다.")
        elif method == "notifications/resources/list_changed":
            self._log("서버가 리소스 목록 변경을 알렸습니다.")

    def _log(self, text: str) -> None:
        if self._log_file:
            try:
                self._log_file.write(f"{text}\n")
                self._log_file.flush()
            except Exception:
                pass

    def _read_loop(self) -> None:
        assert self._proc is not None and self._proc.stdout is not None
        try:
            for raw in self._proc.stdout:
                if not raw:
                    break
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    message = json.loads(line)
                except json.JSONDecodeError:
                    self._log(f"[protocol] JSON이 아님: {line[:200]}")
                    continue
                try:
                    self._dispatch(message)
                except Exception as exc:
                    self._log(f"[dispatch error] {exc}")
        except (ValueError, OSError) as exc:
            if not self.closed:
                self._log(f"[reader stopped] {exc}")
        finally:
            with self._lock:
                for _, (event, holder) in list(self._pending.items()):
                    holder["error"] = {"code": -32000, "message": "서버 프로세스가 종료되었습니다."}
                    event.set()
                self._pending.clear()

    # ------------------------------------------------------------------- tools

    def _fetch_all_tools(self) -> list[dict[str, Any]]:
        tools: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            params: dict[str, Any] = {}
            if cursor:
                params["cursor"] = cursor
            result = self.request("tools/list", params, timeout=self.startup_timeout)
            if not isinstance(result, dict):
                break
            page = result.get("tools") or []
            if isinstance(page, list):
                tools.extend(item for item in page if isinstance(item, dict))
            cursor = result.get("nextCursor")
            if not cursor:
                break
        return tools

    def refresh_tools(self) -> list[dict[str, Any]]:
        self.tools = self._fetch_all_tools()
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
            "tools/call", {"name": name, "arguments": arguments}, timeout=timeout, cancel_event=cancel_event
        )
        return format_tool_result(result)


def format_tool_result(result: Any) -> str:
    if not isinstance(result, dict):
        return str(result) if result is not None else "(빈 응답)"
    parts: list[str] = []
    is_error = bool(result.get("isError"))
    for block in result.get("content") or []:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type == "text":
            text = str(block.get("text", ""))
            if text:
                parts.append(text)
        elif block_type == "image":
            parts.append("[이미지 결과는 텍스트로 변환할 수 없습니다]")
        elif block_type == "resource":
            resource = block.get("resource") or {}
            uri = resource.get("uri", "")
            text = resource.get("text")
            if text is not None:
                parts.append(f"[리소스 {uri}]\n{text}")
            else:
                parts.append(f"[리소스 {uri}] (바이너리 또는 읽기 불가)")
        elif block_type == "audio":
            parts.append("[오디오 결과는 지원하지 않습니다]")
    structured = result.get("structuredContent")
    if structured is not None:
        extra = json.dumps(structured, ensure_ascii=False, indent=2)
        if extra not in parts:
            parts.append("[구조화된 결과]\n" + extra)
    text = "\n".join(part for part in parts if part.strip())
    if not text:
        text = "(도구가 빈 응답을 반환했습니다)"
    if is_error:
        text = "오류: " + text
    return text
