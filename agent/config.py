"""애플리케이션 설정(config.json) 로딩/저장."""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from .workspace import workspace_key

APP_NAME = "CodingAgent"
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "config.json"


def normalize_mcp_transport(value: Any) -> str:
    text = str(value or "stdio").strip().lower().replace("-", "_")
    if text in {"http", "streamable_http", "streamablehttp", "streamable"}:
        return "streamable_http"
    if text in {"stdio", "command", "process"}:
        return "stdio"
    return text


@dataclass
class MCPServerConfig:
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str = ""
    enabled: bool = True
    description: str = ""
    transport: str = "stdio"
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.command = str(self.command or "")
        self.args = [str(a) for a in (self.args or [])]
        self.env = {str(k): str(v) for k, v in (self.env or {}).items()}
        self.cwd = str(self.cwd or "")
        self.enabled = bool(self.enabled)
        self.description = str(self.description or "")
        self.transport = normalize_mcp_transport(self.transport)
        self.url = str(self.url or "").strip()
        self.headers = {str(k): str(v) for k, v in (self.headers or {}).items()}

    def is_usable(self) -> bool:
        if not self.enabled:
            return False
        if self.transport == "streamable_http":
            return self.url.startswith(("http://", "https://"))
        if self.transport == "stdio":
            return bool(self.command.strip())
        return False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "MCPServerConfig":
        return cls(
            command=str(data.get("command", "")),
            args=[str(a) for a in data.get("args", [])],
            env={str(k): str(v) for k, v in (data.get("env") or {}).items()},
            cwd=str(data.get("cwd") or ""),
            enabled=bool(data.get("enabled", True)),
            description=str(data.get("description", "")),
            transport=normalize_mcp_transport(data.get("transport")),
            url=str(data.get("url", "")),
            headers={str(k): str(v) for k, v in (data.get("headers") or {}).items()},
        )


@dataclass
class Config:
    model: str = "gpt-4.1"
    base_url: str = "https://api.openai.com/v1"
    api_key: str = ""
    temperature: float = 0.0
    max_tokens: int = 8192
    max_iterations: int = 1000000
    workspace: str = ""
    shell_auto_approve: bool = False
    mcp_servers: dict[str, MCPServerConfig] = field(default_factory=dict)
    mcp_workspace_states: dict[str, dict[str, bool]] = field(default_factory=dict)
    skills_dirs: list[str] = field(default_factory=lambda: ["skills"])

    @classmethod
    def load(cls, path: Path | None = None) -> "Config":
        target = Path(path) if path else DEFAULT_CONFIG_PATH
        config = cls()
        if target.exists():
            try:
                raw = json.loads(target.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                raw = {}
            config = _config_from_dict(raw)
        if not config.workspace:
            config.workspace = str(PROJECT_ROOT)
        return config

    def save(self, path: Path | None = None) -> None:
        target = Path(path) if path else DEFAULT_CONFIG_PATH
        target.parent.mkdir(parents=True, exist_ok=True)
        data = asdict(self)
        data["mcp_servers"] = {
            name: asdict(server) for name, server in self.mcp_servers.items()
        }
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _config_from_dict(raw: dict[str, Any]) -> Config:
    config = Config()
    for key, value in raw.items():
        if key == "mcp_servers" and isinstance(value, dict):
            servers: dict[str, MCPServerConfig] = {}
            for name, entry in value.items():
                if isinstance(entry, dict) and (entry.get("command") or entry.get("url")):
                    servers[str(name)] = MCPServerConfig.from_dict(entry)
            config.mcp_servers = servers
        elif key == "mcp_workspace_states" and isinstance(value, dict):
            states: dict[str, dict[str, bool]] = {}
            for workspace, mapping in value.items():
                if isinstance(mapping, dict):
                    states[workspace_key(workspace)] = {
                        str(name): bool(flag) for name, flag in mapping.items()
                    }
            config.mcp_workspace_states = states
        elif key == "skills_dirs" and isinstance(value, list):
            config.skills_dirs = [str(v) for v in value]
        elif key in {"model", "base_url", "api_key", "temperature", "max_tokens", "max_iterations", "workspace", "shell_auto_approve"}:
            setattr(config, key, value)
    return config
