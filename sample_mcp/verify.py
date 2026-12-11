"""샘플 MCP 서버를 실제 MCPClient로 연결해 검증합니다.

실행:
  python sample_mcp/verify.py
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

        check("initialize", client.server_info.get("name") == "sample-mcp")
        check("tools/list 개수", len(client.tools) == 4, f"count={len(client.tools)}")

        echo = client.call_tool("echo", {"message": "안녕하세요"})
        check("echo", echo == "안녕하세요", echo)

        added = client.call_tool("add", {"a": 2, "b": 3})
        check("add", added.startswith("5"), added)

        reversed_text = client.call_tool("reverse_text", {"text": "abc"})
        check("reverse_text", reversed_text == "cba", reversed_text)

        now = client.call_tool("get_current_time", {})
        check("get_current_time", bool(now.strip()), now)

        bad = client.call_tool("echo", {})
        check("echo 인자 오류 처리", bad.startswith("오류:"), bad)

        resources = client.list_resources()
        check("resources/list", len(resources) == 1 and resources[0].uri == "sample://hello",
              str([(r.uri, r.name) for r in resources]))

        read = client.request("resources/read", {"uri": "sample://hello"})
        text = ((read or {}).get("contents") or [{}])[0].get("text", "")
        check("resources/read", "샘플 MCP 서버" in text, text)

        prompts = client.list_prompts()
        check("prompts/list", len(prompts) == 1 and prompts[0].get("name") == "greeting",
              str(prompts))

        prompt = client.request("prompts/get", {"name": "greeting", "arguments": {"name": "철수"}})
        prompt_text = (((prompt or {}).get("messages") or [{}])[0].get("content") or {}).get("text", "")
        check("prompts/get", "철수" in prompt_text, prompt_text)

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
