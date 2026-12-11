"""샘플 MCP(Model Context Protocol) 서버.

외부 패키지 없이 Python 표준 라이브러리만으로 동작합니다.
이 프로젝트의 MCP 클라이언트(agent/mcp/client.py)와 동일한 규격을 따릅니다.

프로토콜: 줄바꿈으로 구분된 JSON-RPC 2.0 메시지 (stdio)
지원 메서드:
  - initialize
  - notifications/initialized (알림, 응답 없음)
  - ping
  - tools/list, tools/call
  - resources/list, resources/read
  - prompts/list, prompts/get

실행:
  python sample_mcp/server.py

주의: stdout은 프로토콜 전용이므로 로그는 반드시 stderr로 출력합니다.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "sample-mcp"
SERVER_VERSION = "0.1.0"

TOOLS: list[dict[str, Any]] = [
    {
        "name": "echo",
        "description": "입력한 메시지를 그대로 반환합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "반환할 메시지"},
            },
            "required": ["message"],
        },
    },
    {
        "name": "add",
        "description": "두 숫자의 합을 계산합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "a": {"type": "number", "description": "첫 번째 숫자"},
                "b": {"type": "number", "description": "두 번째 숫자"},
            },
            "required": ["a", "b"],
        },
    },
    {
        "name": "reverse_text",
        "description": "문자열을 거꾸로 뒤집어 반환합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "뒤집을 문자열"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "get_current_time",
        "description": "서버의 현재 로컬 시간을 ISO 8601 형식으로 반환합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]

RESOURCES: list[dict[str, Any]] = [
    {
        "uri": "sample://hello",
        "name": "hello",
        "description": "샘플 리소스: 인사말",
        "mimeType": "text/plain",
    },
]

PROMPTS: list[dict[str, Any]] = [
    {
        "name": "greeting",
        "description": "이름을 받아 인사말 프롬프트를 만듭니다.",
        "arguments": [
            {"name": "name", "description": "인사할 대상 이름", "required": True},
        ],
    },
]


def _log(message: str) -> None:
    print(f"[{SERVER_NAME}] {message}", file=sys.stderr, flush=True)


def _text_result(text: str, *, is_error: bool = False, structured: Any = None) -> dict[str, Any]:
    result: dict[str, Any] = {
        "content": [{"type": "text", "text": text}],
        "isError": is_error,
    }
    if structured is not None:
        result["structuredContent"] = structured
    return result


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "echo":
        message = arguments.get("message")
        if not isinstance(message, str):
            return _text_result("오류: 'message' 문자열 인자가 필요합니다.", is_error=True)
        return _text_result(message)

    if name == "add":
        a, b = arguments.get("a"), arguments.get("b")
        if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
            return _text_result("오류: 'a'와 'b' 숫자 인자가 필요합니다.", is_error=True)
        total = a + b
        return _text_result(str(total), structured={"result": total})

    if name == "reverse_text":
        text = arguments.get("text")
        if not isinstance(text, str):
            return _text_result("오류: 'text' 문자열 인자가 필요합니다.", is_error=True)
        return _text_result(text[::-1])

    if name == "get_current_time":
        now = datetime.now().astimezone()
        return _text_result(now.isoformat(), structured={"datetime": now.isoformat()})

    return _text_result(f"오류: 알 수 없는 도구입니다: {name}", is_error=True)


def _read_resource(uri: str) -> dict[str, Any]:
    if uri == "sample://hello":
        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": "text/plain",
                    "text": "안녕하세요! 이것은 샘플 MCP 서버의 리소스입니다.",
                }
            ]
        }
    raise KeyError(uri)


def _get_prompt(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "greeting":
        target = arguments.get("name") or "세상"
        return {
            "description": "인사말 프롬프트",
            "messages": [
                {
                    "role": "user",
                    "content": {
                        "type": "text",
                        "text": f"{target}에게 한국어로 짧고 친근하게 인사해 주세요.",
                    },
                }
            ],
        }
    raise KeyError(name)


def handle_request(method: str, params: dict[str, Any]) -> Any:
    """요청 메서드를 처리하고 result를 반환합니다. 알 수 없으면 KeyError를 던집니다."""
    if method == "initialize":
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {
                "tools": {},
                "resources": {},
                "prompts": {},
            },
            "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
        }
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        return _call_tool(str(params.get("name") or ""), params.get("arguments") or {})
    if method == "resources/list":
        return {"resources": RESOURCES}
    if method == "resources/read":
        return _read_resource(str(params.get("uri") or ""))
    if method == "prompts/list":
        return {"prompts": PROMPTS}
    if method == "prompts/get":
        return _get_prompt(str(params.get("name") or ""), params.get("arguments") or {})
    raise KeyError(method)


def _send(message: dict[str, Any]) -> None:
    payload = json.dumps(message, ensure_ascii=False)
    sys.stdout.write(payload + "\n")
    sys.stdout.flush()


def _send_result(request_id: Any, result: Any) -> None:
    _send({"jsonrpc": "2.0", "id": request_id, "result": result})


def _send_error(request_id: Any, code: int, message: str) -> None:
    _send({"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}})


def serve() -> None:
    # Windows 콘솔에서도 UTF-8로 읽고 쓰도록 설정합니다.
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
        except Exception:
            pass

    _log(f"서버 시작 (protocol={PROTOCOL_VERSION})")
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError as exc:
            _log(f"JSON 파싱 실패: {exc}")
            _send_error(None, -32700, "파싱 오류")
            continue

        if not isinstance(message, dict):
            _send_error(None, -32600, "잘못된 요청")
            continue

        method = message.get("method", "")
        request_id = message.get("id")
        params = message.get("params") or {}

        # 알림(notification)은 id가 없으므로 응답하지 않습니다.
        if request_id is None:
            _log(f"알림 수신: {method}")
            continue

        try:
            result = handle_request(str(method), params if isinstance(params, dict) else {})
        except KeyError:
            _send_error(request_id, -32601, f"지원하지 않는 메서드: {method}")
            continue
        except Exception as exc:  # 도구 내부 오류를 프로토콜 오류로 변환
            _log(f"처리 오류 ({method}): {exc}")
            _send_error(request_id, -32603, f"내부 오류: {exc}")
            continue
        _send_result(request_id, result)

    _log("서버 종료 (stdin EOF)")


if __name__ == "__main__":
    serve()
