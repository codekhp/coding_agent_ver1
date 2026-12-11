# CodingAgent

PyQt6 기반 로컬 코딩 에이전트 GUI입니다. LLM(OpenAI 호환 API)과 MCP(Model Context Protocol) 도구를 연결해 채팅으로 작업을 수행합니다.

## 실행 방법

```bash
pip install -r requirements.txt
copy config.example.json config.json
# config.json에서 api_key, model, base_url을 본인 설정으로 수정
python main.py
```

> `config.json`은 `.gitignore`에 포함되어 GitHub에 올라가지 않습니다. API 키는 환경 변수 `OPENAI_API_KEY`로도 설정할 수 있습니다.

## 구성

- `main.py` — 진입점
- `agent/` — 에이전트 코어 (설정, LLM 클라이언트, MCP, 도구 레지스트리, 스킬)
- `ui/` — PyQt6 UI (메인 윈도우, 채팅 뷰, 설정/승인/MCP 다이얼로그)
- `sample_mcp/`, `python_mcp/`, `node_mcp/`, `max_double_mcp/` — MCP 서버 예제
- `skills/` — 에이전트 스킬 정의

## MCP 서버

`config.json`의 `mcp_servers`에 서버를 등록하면 에이전트가 도구로 사용할 수 있습니다. 예제 서버는 각 폴더의 `server.py`를 실행해 확인할 수 있습니다.
