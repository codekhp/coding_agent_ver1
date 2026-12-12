"""Python 실행 환경을 제공하는 MCP(Model Context Protocol) 서버.

외부 패키지 없이 Python 표준 라이브러리만으로 동작합니다.
이 프로젝트의 MCP 클라이언트(agent/mcp/client.py)와 동일한 규격을 따릅니다.

프로토콜: 줄바꿈으로 구분된 JSON-RPC 2.0 메시지 (stdio)
지원 메서드:
  - initialize
  - notifications/initialized (알림, 응답 없음)
  - ping
  - tools/list, tools/call
  - resources/list, resources/read

실행:
  python python_mcp/server.py

주의: stdout은 프로토콜 전용이므로 로그는 반드시 stderr로 출력합니다.
보안: 코드는 이 서버가 속한 프로젝트(작업 공간) 안에서만 실행되며,
      cwd/파일 경로는 작업 공간 밖을 벗어날 수 없습니다.
"""
from __future__ import annotations

import importlib.metadata
import json
import os
import platform
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

PROTOCOL_VERSION = "2024-11-05"
SERVER_NAME = "python-mcp"
SERVER_VERSION = "0.1.0"

DEFAULT_TIMEOUT = 30
MAX_TIMEOUT = 300
MAX_OUTPUT_CHARS = 18000

# 작업 공간: 환경 변수 PYTHON_MCP_WORKSPACE가 있으면 그 경로, 없으면
# 이 파일이 있는 python_mcp/ 의 상위 디렉터리(프로젝트 루트)를 사용합니다.
WORKSPACE = Path(
    os.environ.get("PYTHON_MCP_WORKSPACE")
    or os.environ.get("MCP_WORKSPACE")
    or Path(__file__).resolve().parent.parent
).resolve()

TOOLS: list[dict[str, Any]] = [
    {
        "name": "run_python",
        "description": (
            "Python 코드를 실행하고 stdout/stderr/종료 코드를 반환합니다. "
            "코드는 작업 공간 안의 임시 파일로 실행되며, 실행 후 삭제됩니다."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "code": {"type": "string", "description": "실행할 Python 코드"},
                "timeout": {
                    "type": "integer",
                    "description": "타임아웃(초, 기본 30, 최대 300)",
                    "default": DEFAULT_TIMEOUT,
                },
                "cwd": {
                    "type": "string",
                    "description": "실행 디렉터리 (작업 공간 기준 상대 경로, 선택)",
                },
            },
            "required": ["code"],
        },
    },
    {
        "name": "run_python_file",
        "description": "작업 공간 안의 Python 파일을 실행하고 stdout/stderr/종료 코드를 반환합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "실행할 파일 경로 (작업 공간 기준 상대 경로)"},
                "args": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "스크립트에 전달할 인수 목록 (선택)",
                },
                "timeout": {
                    "type": "integer",
                    "description": "타임아웃(초, 기본 30, 최대 300)",
                    "default": DEFAULT_TIMEOUT,
                },
                "cwd": {
                    "type": "string",
                    "description": "실행 디렉터리 (작업 공간 기준 상대 경로, 선택)",
                },
            },
            "required": ["path"],
        },
    },
    {
        "name": "get_python_info",
        "description": "Python 실행 환경 정보(버전, 실행 파일 경로, 플랫폼, 작업 공간)를 반환합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
    {
        "name": "list_installed_packages",
        "description": "현재 Python 환경에 설치된 패키지 목록(name==version)을 반환합니다.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]

RESOURCES: list[dict[str, Any]] = [
    {
        "uri": "python://info",
        "name": "info",
        "description": "Python 실행 환경 정보 (JSON)",
        "mimeType": "application/json",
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


def _clamp_timeout(value: Any) -> int:
    try:
        timeout = int(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return DEFAULT_TIMEOUT
    return max(1, min(timeout, MAX_TIMEOUT))


def _resolve_inside_workspace(raw: str, *, label: str) -> Path:
    """작업 공간 기준 상대/절대 경로를 해석하고, 밖으로 벗어나면 ValueError를 던집니다."""
    candidate = Path(raw)
    resolved = candidate.resolve() if candidate.is_absolute() else (WORKSPACE / candidate).resolve()
    try:
        resolved.relative_to(WORKSPACE)
    except ValueError as exc:
        raise ValueError(f"{label}이(가) 작업 공간 밖에 있습니다: {raw}") from exc
    return resolved


def _resolve_cwd(raw: Any) -> Path:
    if raw is None or (isinstance(raw, str) and not raw.strip()):
        return WORKSPACE
    if not isinstance(raw, str):
        raise ValueError("'cwd' 문자열 인자가 필요합니다.")
    resolved = _resolve_inside_workspace(raw, label="cwd")
    if not resolved.is_dir():
        raise ValueError(f"cwd 디렉터리가 존재하지 않습니다: {raw}")
    return resolved


def _truncate(text: str) -> str:
    if len(text) > MAX_OUTPUT_CHARS:
        return text[:MAX_OUTPUT_CHARS] + "\n...[출력 잘림]"
    return text


def _format_output(returncode: int, stdout: str, stderr: str) -> str:
    parts = [f"종료 코드: {returncode}"]
    if stdout.strip():
        parts.append("--- stdout ---\n" + _truncate(stdout.rstrip()))
    if stderr.strip():
        parts.append("--- stderr ---\n" + _truncate(stderr.rstrip()))
    if not stdout.strip() and not stderr.strip():
        parts.append("(출력 없음)")
    return "\n".join(parts)


def _run_process(cmd: list[str], cwd: Path, timeout: int) -> str:
    env = {**os.environ, "PYTHONUNBUFFERED": "1", "PYTHONIOENCODING": "utf-8"}
    try:
        completed = subprocess.run(
            cmd,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=env,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode("utf-8", "replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode("utf-8", "replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        parts = [f"[시간 초과] {timeout}초 안에 끝나지 않았습니다."]
        if stdout.strip():
            parts.append("--- stdout ---\n" + _truncate(stdout.rstrip()))
        if stderr.strip():
            parts.append("--- stderr ---\n" + _truncate(stderr.rstrip()))
        return "\n".join(parts)
    except OSError as exc:
        return f"오류: 프로세스를 실행할 수 없습니다: {exc}"
    return _format_output(completed.returncode, completed.stdout or "", completed.stderr or "")


def _python_info() -> dict[str, Any]:
    return {
        "executable": sys.executable,
        "version": sys.version.splitlines()[0] if sys.version else "",
        "version_info": list(sys.version_info),
        "platform": platform.platform(),
        "python_implementation": platform.python_implementation(),
        "encoding": sys.getdefaultencoding(),
        "workspace": str(WORKSPACE),
    }


def _call_tool(name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    if name == "run_python":
        code = arguments.get("code")
        if not isinstance(code, str) or not code.strip():
            return _text_result("오류: 'code' 문자열 인자가 필요합니다.", is_error=True)
        try:
            cwd = _resolve_cwd(arguments.get("cwd"))
        except ValueError as exc:
            return _text_result(f"오류: {exc}", is_error=True)
        timeout = _clamp_timeout(arguments.get("timeout", DEFAULT_TIMEOUT))

        tmp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w",
                encoding="utf-8",
                suffix=".py",
                prefix="_mcp_run_",
                dir=str(WORKSPACE),
                delete=False,
            ) as tmp:
                tmp.write(code)
                tmp_path = Path(tmp.name)
            output = _run_process([sys.executable, "-u", str(tmp_path)], cwd, timeout)
        finally:
            if tmp_path is not None:
                try:
                    tmp_path.unlink(missing_ok=True)
                except OSError:
                    pass
        return _text_result(output)

    if name == "run_python_file":
        raw_path = arguments.get("path")
        if not isinstance(raw_path, str) or not raw_path.strip():
            return _text_result("오류: 'path' 문자열 인자가 필요합니다.", is_error=True)
        try:
            script = _resolve_inside_workspace(raw_path, label="path")
            cwd = _resolve_cwd(arguments.get("cwd"))
        except ValueError as exc:
            return _text_result(f"오류: {exc}", is_error=True)
        if not script.is_file():
            return _text_result(f"오류: 파일이 존재하지 않습니다: {raw_path}", is_error=True)
        args = arguments.get("args") or []
        if not isinstance(args, list) or not all(isinstance(a, str) for a in args):
            return _text_result("오류: 'args'는 문자열 목록이어야 합니다.", is_error=True)
        timeout = _clamp_timeout(arguments.get("timeout", DEFAULT_TIMEOUT))
        output = _run_process([sys.executable, "-u", str(script), *args], cwd, timeout)
        return _text_result(output)

    if name == "get_python_info":
        info = _python_info()
        lines = [
            f"실행 파일: {info['executable']}",
            f"버전: {info['version']}",
            f"플랫폼: {info['platform']}",
            f"구현: {info['python_implementation']}",
            f"기본 인코딩: {info['encoding']}",
            f"작업 공간: {info['workspace']}",
        ]
        return _text_result("\n".join(lines), structured=info)

    if name == "list_installed_packages":
        packages = sorted(
            ((dist.metadata.get("Name") or "", dist.version) for dist in importlib.metadata.distributions()),
            key=lambda item: item[0].lower(),
        )
        lines = [f"{name}=={version}" for name, version in packages if name]
        return _text_result(_truncate("\n".join(lines)), structured={"count": len(lines)})

    return _text_result(f"오류: 알 수 없는 도구입니다: {name}", is_error=True)


def _read_resource(uri: str) -> dict[str, Any]:
    if uri == "python://info":
        return {
            "contents": [
                {
                    "uri": uri,
                    "mimeType": "application/json",
                    "text": json.dumps(_python_info(), ensure_ascii=False, indent=2),
                }
            ]
        }
    raise KeyError(uri)


def handle_request(method: str, params: dict[str, Any]) -> Any:
    """요청 메서드를 처리하고 result를 반환합니다. 알 수 없으면 KeyError를 던집니다."""
    if method == "initialize":
        return {
            "protocolVersion": PROTOCOL_VERSION,
            "capabilities": {
                "tools": {},
                "resources": {},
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
        return {"prompts": []}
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

    _log(f"서버 시작 (protocol={PROTOCOL_VERSION}, workspace={WORKSPACE})")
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
