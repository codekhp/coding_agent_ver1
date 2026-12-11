"""config.json 등록 후 MCPManager 경유로 샘플 서버가 동작하는지 검증합니다.

실행:
  python sample_mcp/verify_manager.py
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

    calls = {
        "mcp__sample__echo": {"message": "hi"},
        "mcp__sample__add": {"a": 1, "b": 2},
        "mcp__sample__reverse_text": {"text": "abc"},
        "mcp__sample__get_current_time": {},
    }
    failures: list[str] = []
    for name, args in calls.items():
        result = registry.call(name, args)
        print(f" - {name}: {result!r}")
        if not result or result.startswith("오류"):
            failures.append(name)

    manager.shutdown()
    print("종료 완료")

    if failures:
        print(f"검증 실패: {failures}")
        return 1
    print("매니저 경유 검증 통과 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
