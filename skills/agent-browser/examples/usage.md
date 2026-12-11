# agent-browser 사용 예제

## 트리거 → 스킬 선택

| 사용자 요청 | 먼저 로드할 것 |
|---|---|
| "네이버 열어줘", "폼 입력해줘", "스크린샷 찍어줘" | `agent-browser skills get core` |
| "VS Code / Slack 앱 자동화해줘" | `agent-browser skills get electron` |
| "Slack 읽지 않은 메시지 확인해줘" | `agent-browser skills get slack` |
| "이 앱 QA / 버그 헌트 해줘" | `agent-browser skills get dogfood` |
| "이 사이트 API 클라이언트 만들어줘" | `agent-browser skills get derive-client` |
| "Vercel Sandbox에서 브라우저 돌려줘" | `agent-browser skills get vercel-sandbox` |
| "보호된 Vercel 배포에 접속해줘" | `agent-browser skills get vercel` |
| "AgentCore 클라우드 브라우저 써줘" | `agent-browser skills get agentcore` |

## 기본 흐름

```text
agent-browser --version          # 설치 확인
agent-browser skills get core > core_guide.txt 2>&1   # 핵심 가이드 로드 (필수, 다른 명령보다 먼저)
# 이후 core_guide.txt를 read_file로 읽고, 가이드의 루프/대기/명령 절차를 따름
```

> 주의: `skills get core`는 약 32KB 대용량 출력이라 stdout 직접 캡처 시 타임아웃됩니다.
> 반드시 파일로 리다이렉트한 뒤 `read_file`로 읽습니다. 작업이 끝나면 `core_guide.txt`를 삭제합니다.

## 확인 스크립트

```text
python script/check_agent_browser.py
```

버전, `skills list`, core 가이드 로드를 확인하고, 셋 다 성공하면 종료 코드 0입니다.
