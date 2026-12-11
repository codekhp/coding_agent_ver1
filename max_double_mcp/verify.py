"""max-double MCP 서버를 실제 MCPClient로 연결해 검증합니다.

실행:
  python max_double_mcp/verify.py
"""
from __future__ import annotations

import sys
from pathlib import Path

# Windows 콘솔(cp949)에서도 한글/이모지를 출력할 수 있도록 UTF-8로 재설정합니다.
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent.mcp.client import MCPClient  # noqa: E402


def main() -> int:
    server_path = Path(__file__).resolve().parent / "server.py"
    client = MCPClient(command=sys.executable, args=[str(server_path)])
    failures: list[str] = []

    def check(label: str, condition: bool, detail: str = "") -> None:
        status = "OK " if condition else "FAIL"
        print(f"[{status}] {label}" + (f" — {detail}" if detail else ""))
        if not condition:
            failures.append(label)

    try:
        client.start()
        print(f"서버 정보: {client.server_info}, 프로토콜: {client.protocol_version}")
        print(f"도구 목록: {[t.get('name') for t in client.tools]}")

        check("initialize", client.server_info.get("name") == "max-double-mcp")
        check("tools/list 개수", len(client.tools) == 1, f"count={len(client.tools)}")

        cases = [
            ({"a": 3, "b": 7}, "14"),
            ({"a": 10, "b": 2}, "20"),
            ({"a": -5, "b": -1}, "-2"),
            ({"a": 2.5, "b": 1.5}, "5.0"),
            ({"a": 4, "b": 4}, "8"),
        ]
        for args, expected in cases:
            result = client.call_tool("double_max", args)
            check(f"double_max {args}", result.startswith(expected), result.replace("\n", " | "))

        bad = client.call_tool("double_max", {"a": 1})
        check("double_max 인자 오류 처리", bad.startswith("오류:"), bad)

        bad_type = client.call_tool("double_max", {"a": "3", "b": 7})
        check("double_max 타입 오류 처리", bad_type.startswith("오류:"), bad_type)

        resources = client.list_resources()
        check("resources/list", resources == [], str(resources))

        ping = client.request("ping", {})
        check("ping", ping == {}, str(ping))
    except Exception as exc:
        print(f"[FAIL] 예외 발생: {type(exc).__name__}: {exc}")
        failures.append(str(exc))
    finally:
        client.close()

    if failures:
        print(f"\n검증 실패: {len(failures)}개 — {failures}")
        return 1
    print("\n모든 검증 통과 ✅")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
