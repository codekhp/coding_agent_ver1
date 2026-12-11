# 샘플 MCP 서버

이 프로젝트의 MCP 클라이언트(`agent/mcp/client.py`)와 호환되는 최소 샘플 서버입니다.
외부 패키지 없이 Python 표준 라이브러리만 사용합니다.

## 파일

| 파일 | 설명 |
|---|---|
| `server.py` | MCP 서버 본체 (stdio, JSON-RPC 2.0) |
| `verify.py` | `MCPClient`로 직접 연결해 검증 |
| `verify_manager.py` | `config.json` + `MCPManager` 경유로 검증 |

## 실행

```bash
python sample_mcp/server.py
```

서버는 stdin으로 JSON-RPC 메시지를 줄 단위로 읽고, stdout으로 응답합니다.
로그는 stderr로 출력됩니다 (stdout은 프로토콜 전용).

## 제공 기능

### 도구 (tools)

| 도구 | 설명 | 인자 |
|---|---|---|
| `echo` | 메시지를 그대로 반환 | `message: string` |
| `add` | 두 숫자의 합 | `a: number`, `b: number` |
| `reverse_text` | 문자열 뒤집기 | `text: string` |
| `get_current_time` | 현재 로컬 시간 (ISO 8601) | 없음 |

### 리소스 (resources)

- `sample://hello` — 인사말 텍스트

### 프롬프트 (prompts)

- `greeting` — 이름(`name`)을 받아 인사말 프롬프트 생성

## 이 앱에 등록하기

`config.json`의 `mcp_servers`에 이미 등록되어 있습니다.

```json
"mcp_servers": {
  "sample": {
    "command": "python",
    "args": ["sample_mcp/server.py"],
    "env": {},
    "cwd": "",
    "enabled": true,
    "description": "샘플 MCP 서버 (echo/add/reverse_text/get_current_time)"
  }
}
```

앱을 재시작하면 도구가 `mcp__sample__echo` 같은 이름으로 노출됩니다.

## 검증

```bash
python sample_mcp/verify.py
python sample_mcp/verify_manager.py
```

## 프로토콜 메모

- 프로토콜 버전: `2024-11-05`
- 메시지 형식: 줄바꿈으로 구분된 JSON-RPC 2.0
- 지원 메서드: `initialize`, `ping`, `tools/list`, `tools/call`,
  `resources/list`, `resources/read`, `prompts/list`, `prompts/get`
- 알림(`notifications/initialized` 등)은 id가 없으므로 응답하지 않습니다.
