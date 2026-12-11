"""샘플 MCP 서버가 이 에이전트에 연결됐는지 실제 실행 경로로 검증합니다.

경로: Config.load() -> MCPManager.start_all() -> register_tools()
      -> ToolRegistry.schemas() (AgentRunner가 LLM에 전달하는 도구 목록)
      -> registry.call() (AgentRunner가 도구 호출 시 사용하는 경로)

실행:
  python sample_mcp/verify_agent.py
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
from agent.prompts import build_system_prompt  # noqa: E402
from agent.tools.registry import ToolRegistry  # noqa: E402


def main() -> int:
    failures: list[str] = []

    def check(label: str, condition: bool, detail: str = "") -> None:
        status = "OK " if condition else "FAIL"
        print(f"[{status}] {label}" + (f" — {detail}" if detail else ""))
        if not condition:
            failures.append(label)

    config = Config.load()
    check("config에 sample 서버 등록", "sample" in config.mcp_servers,
          str(list(config.mcp_servers.keys())))

    workspace = Path(config.workspace or Path(__file__).resolve().parent.parent)
    manager = MCPManager(config, workspace)
    check("MCPManager가 서버 인식", "sample" in manager.servers,
          str(list(manager.servers.keys())))

    status = manager.start_all()
    print("서버 상태:", status)
    state = manager.servers.get("sample")
    check("서버 ready 상태", state is not None and state.state == "ready",
          f"state={state.state if state else None}, error={state.error if state else None}")
    check("도구 4개 발견", state is not None and len(state.tools) == 4,
          str([t.get("name") for t in state.tools] if state else []))

    registry = ToolRegistry()
    added = manager.register_tools(registry)
    names = registry.names()
    print("레지스트리 도구:", names)
    check("레지스트리에 MCP 도구 등록", added == 4, f"added={added}")
    check("네임스페이스 이름", "mcp__sample__echo" in names, str(names))

    # AgentRunner가 LLM에 넘기는 스키마에 MCP 도구가 포함되는지
    schemas = registry.schemas()
    schema_names = [s["function"]["name"] for s in schemas]
    check("LLM 스키마에 MCP 도구 포함", "mcp__sample__add" in schema_names, str(schema_names))

    # 시스템 프롬프트에 MCP 섹션이 들어가는지 (MainWindow._system_prompt 경로)
    mcp_servers = [
        {"name": s.name, "tool_count": len(s.tools), "state": s.state}
        for s in manager.servers.values()
        if s.state == "ready"
    ]
    prompt = build_system_prompt(workspace, schemas, [], mcp_servers)
    check("시스템 프롬프트에 MCP 섹션", "외부 MCP 도구" in prompt and "sample" in prompt)

    # AgentRunner가 실제로 호출하는 경로로 도구 실행
    cases = {
        "mcp__sample__echo": ({"message": "안녕하세요"}, "안녕하세요"),
        "mcp__sample__add": ({"a": 2, "b": 3}, "5"),
        "mcp__sample__reverse_text": ({"text": "abc"}, "cba"),
        "mcp__sample__get_current_time": ({}, None),  # 값은 동적이라 비어있지 않은지만 확인
    }
    for tool_name, (args, expected) in cases.items():
        result = registry.call(tool_name, args)
        if expected is None:
            ok = bool(result.strip()) and not result.startswith("오류:")
        else:
            ok = result.startswith(expected)
        check(f"도구 호출 {tool_name}", ok, result.splitlines()[0] if result else "(빈 결과)")

    manager.shutdown()

    if failures:
        print(f"\n검증 실패: {len(failures)}개 — {failures}")
        return 1
    print("\n에이전트 연결 검증 통과 ✅ (앱 재시작 시 자동으로 연결됩니다)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
