"""MCP 서버 등록을 강제하는 에이전트 도구."""
from __future__ import annotations

import json
import shlex
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from ..config import DEFAULT_CONFIG_PATH, Config, MCPServerConfig, normalize_mcp_transport
from ..mcp.manager import MCPManager
from .registry import Tool


def _as_bool(value: Any, default: bool) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in {"true", "1", "yes", "y", "on"}:
        return True
    if text in {"false", "0", "no", "n", "off", ""}:
        return False
    return default


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return _split_command_line(value)
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return [str(value)]


def _string_dict(value: Any) -> dict[str, str]:
    if value is None:
        return {}
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return {}
        try:
            parsed = json.loads(text)
        except json.JSONDecodeError:
            return {}
        value = parsed
    if isinstance(value, dict):
        return {str(k): str(v) for k, v in value.items()}
    return {}


def _split_command_line(text: str) -> list[str]:
    if not text.strip():
        return []
    try:
        parts = shlex.split(text, posix=False)
    except ValueError:
        parts = text.split()
    cleaned: list[str] = []
    for part in parts:
        if len(part) >= 2 and part[0] == part[-1] and part[0] in "\"'":
            part = part[1:-1]
        cleaned.append(part)
    return cleaned


def _public_url(url: str) -> str:
    try:
        parts = urlsplit(url)
        return urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    except ValueError:
        return url


def create_add_mcp_server_tool(
    manager_getter: Callable[[], MCPManager | None],
    on_changed: Callable[[], None] | None = None,
) -> Tool:
    def notify() -> None:
        if on_changed is None:
            return
        try:
            on_changed()
        except Exception:
            pass

    def add_mcp_server(
        name: str,
        transport: str = "stdio",
        command: str = "",
        args: Any = None,
        env: Any = None,
        cwd: str = "",
        url: str = "",
        headers: Any = None,
        enabled: Any = True,
        start: Any = True,
        overwrite: Any = False,
        description: str = "",
        **_ignored: Any,
    ) -> str:
        manager = manager_getter()
        if manager is None:
            return "오류: MCP 매니저가 아직 초기화되지 않았습니다."
        server_name = str(name or "").strip()
        if not server_name:
            return "오류: 서버 이름(name)이 필요합니다."

        transport_norm = normalize_mcp_transport(transport)
        parsed_args = _string_list(args)
        parsed_command = str(command or "").strip()
        if transport_norm == "stdio" and parsed_command:
            parts = _split_command_line(parsed_command)
            if len(parts) > 1:
                parsed_command = parts[0]
                parsed_args = parts[1:] + parsed_args
            elif parts:
                parsed_command = parts[0]

        server_config = MCPServerConfig(
            command=parsed_command,
            args=parsed_args,
            env=_string_dict(env),
            cwd=str(cwd or ""),
            enabled=_as_bool(enabled, True),
            description=str(description or ""),
            transport=transport_norm,
            url=str(url or "").strip(),
            headers=_string_dict(headers),
        )
        if transport_norm == "streamable_http":
            if not server_config.url.startswith(("http://", "https://")):
                return "오류: streamable_http에는 http/https url이 필요합니다."
        elif transport_norm == "stdio":
            if not server_config.command.strip():
                return "오류: stdio에는 command가 필요합니다."
        else:
            return f"오류: 지원하지 않는 transport입니다: {transport_norm}"

        try:
            manager.reload_if_changed()
        except Exception:
            pass

        def disk_server_names() -> set[str]:
            try:
                return set(Config.load().mcp_servers)
            except Exception:
                return set()

        exists = server_name in manager.servers or server_name in manager.config.mcp_servers
        if not exists and server_name in disk_server_names():
            exists = True
            try:
                manager.reload_from_config()
            except Exception:
                pass
            exists = server_name in manager.servers or server_name in manager.config.mcp_servers
            if not exists:
                return f"오류: '{server_name}'가 config.json에만 있어 덮어쓰기 전에 재읽기에 실패했습니다."

        if exists and not _as_bool(overwrite, False):
            return f"오류: 이미 등록된 MCP 서버입니다: {server_name}. 덮어쓰려면 overwrite=true를 지정하세요."

        try:
            if exists:
                manager.remove_server(server_name)
            manager.add_server(server_name, server_config)
        except ValueError as exc:
            return f"오류: {exc}"
        except Exception as exc:
            return f"오류: MCP 서버 등록 실패: {type(exc).__name__}: {exc}"

        try:
            manager.config.save()
        except Exception as exc:
            notify()
            return f"오류: config.json 저장 실패: {type(exc).__name__}: {exc}"

        try:
            fresh = Config.load()
        except Exception as exc:
            notify()
            return f"오류: config.json 재읽기 실패: {type(exc).__name__}: {exc}"
        saved = fresh.mcp_servers.get(server_name)
        if saved is None:
            notify()
            return f"오류: config.json에 MCP 서버가 반영되지 않았습니다: {server_name}"
        if saved.transport != server_config.transport:
            notify()
            return f"오류: config.json 반영 불일치({server_name}.transport={saved.transport})"
        if transport_norm == "streamable_http" and saved.url != server_config.url:
            notify()
            return f"오류: config.json 반영 불일치({server_name}.url)"
        if transport_norm == "stdio" and saved.command != server_config.command:
            notify()
            return f"오류: config.json 반영 불일치({server_name}.command)"

        try:
            manager.reload_from_config()
        except Exception as exc:
            notify()
            return f"오류: '{server_name}'은 config.json에 저장됐지만 재읽기 실패: {type(exc).__name__}: {exc}"

        if server_name not in Config.load().mcp_servers:
            notify()
            return f"오류: 재읽기 후 config.json에서 MCP 서버를 찾을 수 없습니다: {server_name}"

        should_start = _as_bool(start, True) and server_config.enabled
        state = manager.get_state(server_name)
        if should_start:
            if state is None:
                notify()
                return f"오류: '{server_name}'은 config.json에 저장됐지만 실행 목록에 없습니다."
            ok = manager.start_server(server_name)
            state = manager.get_state(server_name)
            notify()
            target = _public_url(server_config.url) if transport_norm == "streamable_http" else server_config.command
            if not ok:
                detail = state.error if state is not None else None
                state_text = state.state if state is not None else "missing"
                return (
                    f"오류: '{server_name}' 서버는 config.json({DEFAULT_CONFIG_PATH})에 저장됐지만 시작 실패: "
                    f"{detail or state_text} (transport={transport_norm}, target={target})"
                )
            tool_names = []
            if state is not None:
                tool_names = [str(t.get("name")) for t in state.tools if isinstance(t, dict) and t.get("name")]
            tools_text = ", ".join(tool_names[:20]) if tool_names else "없음"
            more = f" 외 {len(tool_names) - 20}개" if len(tool_names) > 20 else ""
            return (
                f"MCP 서버 '{server_name}'을 config.json에 저장하고 시작했습니다 "
                f"({DEFAULT_CONFIG_PATH}, transport={transport_norm}, target={target}). "
                f"도구 {len(tool_names)}개: {tools_text}{more}"
            )

        notify()
        target = _public_url(server_config.url) if transport_norm == "streamable_http" else server_config.command
        state_text = "비활성화됨" if not server_config.enabled else "등록만 됨(시작 안 함)"
        return (
            f"MCP 서버 '{server_name}'을 config.json에 저장했습니다 "
            f"({DEFAULT_CONFIG_PATH}, transport={transport_norm}, target={target}, {state_text})."
        )

    return Tool(
        name="add_mcp_server",
        description=(
            "MCP 서버를 config.json에 확실히 저장하고 다시 읽어 실행 중 목록에 반영합니다. "
            "transport=stdio이면 command/args/env/cwd를 사용하고, transport=streamable_http이면 url/headers를 사용합니다. "
            "이미 같은 이름이 있으면 overwrite=true일 때만 덮어씁니다. start=true이면 저장 후 바로 시작합니다."
        ),
        parameters={
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "MCP 서버 이름"},
                "transport": {
                    "type": "string",
                    "enum": ["stdio", "streamable_http"],
                    "description": "전송 방식. 기본값 stdio",
                },
                "command": {"type": "string", "description": "stdio 실행 명령 또는 실행 파일 경로"},
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "stdio 명령 인수 배열",
                },
                "env": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "stdio 프로세스 환경변수",
                },
                "cwd": {"type": "string", "description": "stdio 프로세스 작업 디렉터리. 비어 있으면 앱 루트"},
                "url": {"type": "string", "description": "streamable_http MCP 엔드포인트 URL"},
                "headers": {
                    "type": "object",
                    "additionalProperties": {"type": "string"},
                    "description": "streamable_http 요청 헤더",
                },
                "enabled": {"type": "boolean", "description": "활성 서버로 등록할지 여부. 기본값 true"},
                "start": {"type": "boolean", "description": "저장 후 바로 시작할지 여부. 기본값 true"},
                "overwrite": {"type": "boolean", "description": "같은 이름이 있을 때 덮어쓸지 여부. 기본값 false"},
                "description": {"type": "string", "description": "서버 설명"},
            },
            "required": ["name"],
        },
        handler=add_mcp_server,
    )
