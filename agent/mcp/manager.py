"""MCP 서버 매니저: 서버 프로세스 수명주기와 도구 등록."""
from __future__ import annotations

import logging
import re
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from ..approvals import ApprovalService  # noqa: F401
from ..config import DEFAULT_CONFIG_PATH, PROJECT_ROOT, Config, MCPServerConfig, normalize_mcp_transport
from ..tools.registry import Tool, ToolRegistry
from ..workspace import workspace_key
from .client import MCPClient, MCPError
from .http_client import StreamableHTTPMCPClient

log = logging.getLogger(__name__)

NAMESPACE_PREFIX = "mcp"
TOOL_NAME_LIMIT = 64


def _safe_tool_name(server: str, tool: str) -> str:
    raw = f"{NAMESPACE_PREFIX}__{server}__{tool}"
    cleaned = re.sub(r"[^A-Za-z0-9_\-]", "_", raw)
    return cleaned[:TOOL_NAME_LIMIT]


def _configs_differ(a: MCPServerConfig, b: MCPServerConfig) -> bool:
    return (
        a.transport != b.transport
        or a.command != b.command
        or list(a.args) != list(b.args)
        or dict(a.env) != dict(b.env)
        or a.cwd != b.cwd
        or a.enabled != b.enabled
        or a.description != b.description
        or a.url != b.url
        or dict(a.headers) != dict(b.headers)
    )


def _resolve_app_path(value: str) -> str:
    path = Path(str(value)).expanduser()
    if path.is_absolute():
        return str(path)
    return str((PROJECT_ROOT / path).resolve())


def _resolve_app_command(command: str) -> str:
    text = str(command)
    if not text:
        return text
    path = Path(text).expanduser()
    if path.is_absolute() or "/" in text or "\\" in text or text in {".", ".."}:
        return _resolve_app_path(text)
    return text


def _resolve_app_args(args: list[str]) -> list[str]:
    resolved: list[str] = []
    for raw in args:
        text = str(raw)
        path = Path(text).expanduser()
        if not path.is_absolute() and ("/" in text or "\\" in text):
            candidate = (PROJECT_ROOT / path).resolve()
            if candidate.exists():
                resolved.append(str(candidate))
                continue
        resolved.append(text)
    return resolved


def _config_file_signature(path: Path = DEFAULT_CONFIG_PATH) -> tuple[int, int] | None:
    try:
        stat = path.stat()
    except OSError:
        return None
    return (stat.st_mtime_ns, stat.st_size)


class MCPServerState:
    def __init__(self, name: str, config: MCPServerConfig) -> None:
        self.name = name
        self.config = config
        self.client: MCPClient | StreamableHTTPMCPClient | None = None
        self.tools: list[dict[str, Any]] = []
        self.resources: list[Any] = []
        self.prompts: list[dict[str, Any]] = []
        self.state = "disabled"
        self.connected = True
        self.error: str | None = None
        self.registered_names: list[str] = []

    @property
    def tool_count(self) -> int:
        return len(self.tools)

    @property
    def description(self) -> str:
        return self.config.description

    def status(self) -> dict[str, Any]:
        display_command = (
            self.config.url
            if self.config.transport == "streamable_http"
            else f"{self.config.command} {' '.join(self.config.args)}".strip()
        )
        return {
            "name": self.name,
            "state": self.state,
            "tool_count": len(self.tools),
            "tool_names": [str(t.get("name")) for t in self.tools if isinstance(t, dict) and t.get("name")],
            "connected": self.connected,
            "error": self.error,
            "description": self.config.description,
            "command": display_command,
            "transport": self.config.transport,
            "url": self.config.url,
        }


class MCPManager:
    def __init__(self, config: Config, workspace: Path | None = None) -> None:
        self.config = config
        self.workspace = Path(workspace).resolve() if workspace else None
        self._workspace_key = workspace_key(self.workspace)
        self.registry: ToolRegistry | None = None
        self._lock = threading.RLock()
        self.servers: dict[str, MCPServerState] = {}
        for name, server_config in config.mcp_servers.items():
            if server_config.is_usable():
                state = MCPServerState(name, server_config)
                state.connected = self._connected_setting(name)
                if not state.connected:
                    state.state = "stopped"
                self.servers[name] = state
        self._config_signature = _config_file_signature()

    def bind_registry(self, registry: ToolRegistry) -> None:
        self.registry = registry

    def __len__(self) -> int:
        return len(self.servers)

    def start_all(self) -> list[dict[str, Any]]:
        targets: list[MCPServerState] = []
        for state in self.servers.values():
            if state.connected:
                targets.append(state)
            else:
                state.state = "stopped"
        if not targets:
            return self.status_list()
        with ThreadPoolExecutor(max_workers=len(targets), thread_name_prefix="mcp-start") as pool:
            futures = {state.name: pool.submit(self._start_one, state) for state in targets}
            for name, future in futures.items():
                try:
                    future.result()
                except Exception as exc:  # 각 서버 실패를 격리한다.
                    log.warning("MCP 서버 시작 실패 (%s): %s", name, exc)
        return self.status_list()

    def _start_one(self, state: MCPServerState) -> None:
        state.state = "starting"
        state.error = None
        if state.config.transport == "streamable_http":
            client: MCPClient | StreamableHTTPMCPClient = StreamableHTTPMCPClient(
                url=state.config.url,
                headers=state.config.headers,
            )
        else:
            cwd_value = str(state.config.cwd or "").strip()
            cwd = _resolve_app_path(cwd_value) if cwd_value else str(PROJECT_ROOT)
            env = dict(state.config.env or {})
            if self.workspace is not None:
                # 에이전트 작업공간을 MCP 서버에 자동 전달한다.
                # 서버별 전용 env(PYTHON_MCP_WORKSPACE 등)가 있으면 그쪽을 우선하고,
                # 없으면 범용 MCP_WORKSPACE를 넣어 서버가 자기 위치가 아닌
                # 현재 작업공간을 기준으로 동작하게 한다.
                env.setdefault("MCP_WORKSPACE", str(self.workspace))
                upper_name = state.name.upper()
                env.setdefault(f"{upper_name}_MCP_WORKSPACE", str(self.workspace))
            client = MCPClient(
                command=_resolve_app_command(state.config.command),
                args=_resolve_app_args(state.config.args),
                env=env,
                cwd=cwd,
            )
        try:
            client.start()
        except MCPError as exc:
            state.state = "error"
            state.error = str(exc)
            client.close()
            return
        state.client = client
        state.tools = list(client.tools)
        try:
            state.resources = client.list_resources()
            state.prompts = client.list_prompts()
        except Exception:
            pass
        state.state = "ready"

    def status_list(self) -> list[dict[str, Any]]:
        return [state.status() for state in self.servers.values()]

    def register_tools(self, registry: ToolRegistry) -> int:
        added = 0
        for state in self.servers.values():
            if state.state != "ready" or state.client is None:
                continue
            added += self._register_state_tools(state, registry)
        return added

    def refresh_tools(self, registry: ToolRegistry) -> int:
        added = 0
        for state in self.servers.values():
            if state.state != "ready" or state.client is None:
                continue
            if getattr(state.client, "tools_dirty", False):
                try:
                    state.tools = list(state.client.refresh_tools())
                except Exception as exc:
                    state.error = f"도구 목록 갱신 실패: {exc}"
                    log.warning("MCP 도구 목록 갱신 실패 (%s): %s", state.name, exc)
                    continue
                self._prune_state_tools(state, registry)
            added += self._register_state_tools(state, registry)
        return added

    def _register_state_tools(self, state: MCPServerState, registry: ToolRegistry) -> int:
        if state.state != "ready" or state.client is None:
            return 0
        added = 0
        for tool in state.tools:
            tool_name = str(tool.get("name") or "")
            if not tool_name:
                continue
            namespaced = _safe_tool_name(state.name, tool_name)
            if registry.get(namespaced) is not None:
                continue

            def make_handler(server_name: str, original_name: str, client: Any):
                def handler(cancel_event: Any = None, **arguments: Any) -> str:
                    try:
                        return client.call_tool(original_name, arguments, cancel_event=cancel_event)
                    except MCPError as exc:
                        if str(exc).startswith("[중단됨]"):
                            return "[중단됨] 사용자가 실행을 중단했습니다."
                        return f"오류: MCP 도구 실행 실패: {exc}"
                    except Exception as exc:
                        return f"오류: MCP 도구 실행 실패: {type(exc).__name__}: {exc}"

                return handler

            schema = tool.get("inputSchema")
            if not isinstance(schema, dict):
                schema = {"type": "object", "properties": {}}
            schema.setdefault("type", "object")
            registry.register(
                Tool(
                    name=namespaced,
                    description=(tool.get("description") or f"{state.name} 서버의 {tool_name} 도구").strip(),
                    parameters=schema,
                    handler=make_handler(state.name, tool_name, state.client),
                )
            )
            state.registered_names.append(namespaced)
            added += 1
        return added

    # ---------------------------------------------------------- runtime ops

    def _connected_setting(self, name: str) -> bool:
        mapping = self.config.mcp_workspace_states.get(self._workspace_key) or {}
        return bool(mapping.get(name, True))

    def is_connected(self, name: str) -> bool:
        state = self.servers.get(name)
        if state is not None:
            return state.connected
        return self._connected_setting(name)

    def set_connected(self, name: str, connected: bool) -> bool:
        if name not in self.servers:
            return False
        if connected:
            return self.start_server(name)
        return self.stop_server(name)

    def _persist_connected(self, state: MCPServerState, connected: bool) -> None:
        flag = bool(connected)
        with self._lock:
            state.connected = flag
            mapping = self.config.mcp_workspace_states.setdefault(self._workspace_key, {})
            mapping[state.name] = flag
        self._save_config()

    def _save_config(self) -> None:
        try:
            self.config.save()
            self._config_signature = _config_file_signature()
        except Exception as exc:  # 저장 실패가 실행을 막지 않는다.
            log.warning("MCP 설정 저장 실패: %s", exc)

    def get_state(self, name: str) -> MCPServerState | None:
        return self.servers.get(name)

    def add_server(self, name: str, server_config: MCPServerConfig) -> MCPServerState:
        name = name.strip()
        if not name:
            raise ValueError("서버 이름이 비어 있습니다.")
        transport = normalize_mcp_transport(server_config.transport)
        server_config.transport = transport
        if transport == "streamable_http":
            if not server_config.url.startswith(("http://", "https://")):
                raise ValueError("Streamable HTTP URL이 필요합니다.")
        elif transport == "stdio":
            if not server_config.command.strip():
                raise ValueError("실행 명령이 비어 있습니다.")
        else:
            raise ValueError(f"지원하지 않는 MCP 전송 방식입니다: {transport}")
        with self._lock:
            if name in self.servers or name in self.config.mcp_servers:
                raise ValueError(f"이미 등록된 MCP 서버입니다: {name}")
            state = MCPServerState(name, server_config)
            self.servers[name] = state
            self.config.mcp_servers[name] = server_config
        self._save_config()
        return state

    def remove_server(self, name: str) -> bool:
        with self._lock:
            state = self.servers.pop(name, None)
            self.config.mcp_servers.pop(name, None)
            for mapping in self.config.mcp_workspace_states.values():
                mapping.pop(name, None)
        if state is None:
            self._save_config()
            return False
        self._unregister_state_tools(state)
        self._close_client(state)
        self._save_config()
        return True

    def start_server(self, name: str) -> bool:
        state = self.servers.get(name)
        if state is None:
            return False
        self._persist_connected(state, True)
        self._unregister_state_tools(state)
        self._close_client(state)
        self._start_one(state)
        if state.state == "ready" and self.registry is not None and state.client is not None:
            self._register_state_tools(state, self.registry)
        return state.state == "ready"

    def stop_server(self, name: str) -> bool:
        state = self.servers.get(name)
        if state is None:
            return False
        self._persist_connected(state, False)
        self._unregister_state_tools(state)
        self._close_client(state)
        state.tools = []
        state.resources = []
        state.prompts = []
        state.error = None
        state.state = "stopped"
        return True

    def restart_server(self, name: str) -> bool:
        if name not in self.servers:
            return False
        self.stop_server(name)
        return self.start_server(name)

    def config_changed_on_disk(self) -> bool:
        return _config_file_signature() != getattr(self, "_config_signature", None)

    def reload_if_changed(self):
        if not self.config_changed_on_disk():
            return None
        return self.reload_from_config()

    def reload_from_config(self, path: Path | None = None) -> dict[str, list[str]]:
        """config.json을 다시 읽어 실행 중 서버 목록을 동기화한다.

        새로 추가된 활성화 서버는 바로 시작하고, 사라진 서버는 중단·삭제하며,
        설정이 바뀐 실행 중 서버는 재연결한다. 재시작 없이 적용된다.
        """
        fresh = self.config.load(path)
        file_servers = fresh.mcp_servers
        with self._lock:
            tracked = set(self.servers)
            desired = {
                name
                for name, cfg in file_servers.items()
                if cfg.is_usable()
            }
            to_remove = tracked - desired
            to_add = desired - tracked
            to_check = tracked & desired

        removed: list[str] = []
        added: list[str] = []
        restarted: list[str] = []
        updated: list[str] = []

        for name in sorted(to_remove):
            self.remove_server(name)
            removed.append(name)

        for name in sorted(to_check):
            state = self.servers.get(name)
            if state is None:
                continue
            new_config = file_servers[name]
            if not _configs_differ(state.config, new_config):
                continue
            was_ready = state.state == "ready"
            state.config = new_config
            with self._lock:
                self.config.mcp_servers[name] = new_config
            if was_ready and self.restart_server(name):
                restarted.append(name)
            else:
                updated.append(name)

        for name in sorted(to_add):
            new_config = file_servers[name]
            with self._lock:
                self.config.mcp_servers[name] = new_config
                if name not in self.servers:
                    self.servers[name] = MCPServerState(name, new_config)
            state = self.servers[name]
            state.connected = self._connected_setting(name)
            if state.connected:
                self.start_server(name)
            else:
                state.state = "stopped"
            added.append(name)

        with self._lock:
            self.config.mcp_servers = dict(file_servers)
        self._save_config()
        return {"added": added, "removed": removed, "restarted": restarted, "updated": updated}

    def _close_client(self, state: MCPServerState) -> None:
        if state.client is not None:
            try:
                state.client.close()
            except Exception:
                pass
            state.client = None

    def _unregister_state_tools(self, state: MCPServerState) -> None:
        if self.registry is not None:
            for tool_name in state.registered_names:
                self.registry.unregister(tool_name)
        state.registered_names.clear()

    def _prune_state_tools(self, state: MCPServerState, registry: ToolRegistry) -> None:
        desired = {
            _safe_tool_name(state.name, str(tool.get("name") or ""))
            for tool in state.tools
            if tool.get("name")
        }
        kept: list[str] = []
        for tool_name in state.registered_names:
            if tool_name in desired:
                kept.append(tool_name)
            else:
                registry.unregister(tool_name)
        state.registered_names = kept

    def shutdown(self) -> None:
        for state in self.servers.values():
            if state.client is not None:
                try:
                    state.client.close()
                except Exception:
                    pass
        self.servers.clear()
