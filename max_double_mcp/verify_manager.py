"""config.json 등록 후 MCPManager 경유로 max-double 서버가 동작하는지 검증합니다.

실행:
  python max_double_mcp/verify_manager.py
"""
from __future__ import annotations

import sys
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.config import Config  # noqa: E402
from agent.mcp.manager import MCPManager  # noqa: E402
from agent.tools.registry import ToolRegistry  # noqa: E402


def main() -> int:
    config = Config.load()
    print("등록된 MCP 서버:", list(config.mcp_servers.keys()))

    manager = MCPManager(config, Path(config.workspace))
    print("매니저 서버:", list(manager.servers.keys()))

    status = manager.start_all()
    print("상태:", status)

    registry = ToolRegistry()
    added = manager.register_tools(registry)
    print("등록된 도구:", added, registry.names())

    failures: list[str] = []
    tool_name = "mcp__max_double__double_max"
    if tool_name not in registry.names():
        failures.append(f"{tool_name} 미등록")
    else:
        result = registry.call(tool_name, {"a": 3, "b": 7})
        print(f" - {tool_name}: {result!r}")
        if not result.startswith("14"):
            failures.append(tool_name)

    manager.shutdown()
    print("종료 완료")

    if failures:
        print(f"검증 실패: {failures}")
        return 1
    print("매니저 경유 검증 통과 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
