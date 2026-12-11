"""Python MCP 서버를 실제 MCPClient로 연결해 검증합니다.

실행:
  python python_mcp/verify.py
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

        check("initialize", client.server_info.get("name") == "python-mcp")
        check("tools/list 개수", len(client.tools) == 4, f"count={len(client.tools)}")

        info = client.call_tool("get_python_info", {})
        check("get_python_info", "버전:" in info and "작업 공간:" in info, info.splitlines()[1] if info else "")

        ran = client.call_tool("run_python", {"code": "print(2 + 3)"})
        check("run_python", "종료 코드: 0" in ran and "5" in ran, ran.replace("\n", " | "))

        err = client.call_tool("run_python", {"code": "raise ValueError('boom')"})
        check("run_python 오류 출력", "ValueError" in err and "boom" in err, err.replace("\n", " | ")[:120])

        bad = client.call_tool("run_python", {})
        check("run_python 인자 오류 처리", bad.startswith("오류:"), bad)

        outside = client.call_tool("run_python_file", {"path": "../outside.py"})
        check("run_python_file 작업 공간 밖 차단", outside.startswith("오류:"), outside)

        packages = client.call_tool("list_installed_packages", {})
        check("list_installed_packages", "==" in packages, f"lines={len(packages.splitlines())}")

        resources = client.list_resources()
        check("resources/list", len(resources) == 1 and resources[0].uri == "python://info",
              str([(r.uri, r.name) for r in resources]))

        read = client.request("resources/read", {"uri": "python://info"})
        text = ((read or {}).get("contents") or [{}])[0].get("text", "")
        check("resources/read", "executable" in text, text[:80])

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
