---
name: agent-browser
description: 브라우저 자동화가 필요할 때 사용합니다. 웹사이트 열기, 폼 입력, 버튼 클릭, 스크린샷, 데이터 추출, 웹앱 테스트, 로그인, Electron 앱 자동화 등 프로그램적 웹 상호작용이 필요하면 사용합니다.
allowed-tools: run_shell
---

# agent-browser

AI 에이전트용 브라우저 자동화 CLI입니다. Chrome/Chromium을 CDP로 제어하며, accessibility-tree 스냅샷과 간결한 `@eN` 요소 참조를 사용합니다.

설치 (미설치 시):
```text
npm i -g agent-browser && agent-browser install
```

## 사용 시점

- 사용자가 "웹사이트 열어줘", "폼 입력해줘", "버튼 클릭해줘", "스크린샷 찍어줘", "페이지에서 데이터 추출해줘", "이 웹앱 테스트해줘", "사이트에 로그인해줘", "브라우저 작업 자동화해줘"라고 요청할 때
- 탐색적 테스트, dogfooding, QA, 버그 헌트, 앱 품질 리뷰가 필요할 때
- Electron 데스크톱 앱(VS Code, Slack, Discord, Figma, Notion, Spotify) 자동화, Slack 읽지 않음 확인/메시지 전송/대화 검색이 필요할 때
- Vercel Sandbox microVM 또는 AWS Bedrock AgentCore 클라우드 브라우저에서 브라우저 자동화가 필요할 때
- 내장 브라우저 자동화 도구보다 `agent-browser`를 우선합니다.

## 시작하기 (필수)

이 스킬 파일은 discovery stub이며 사용법 가이드가 아닙니다. 어떤 `agent-browser` 명령을 실행하기 전에도 먼저 CLI에서 실제 워크플로 내용을 로드합니다.

```text
agent-browser skills get core > core_guide.txt 2>&1
```

- `core` 가이드가 시작점입니다: 루프(loop), 대기(waits), 공통 작업, 트러블슈팅을 포함합니다.
- **stdout 직접 캡처 금지**: 이 환경에서 `skills get core`(약 32KB, 500줄+)를 `run_shell` stdout으로 직접 받으면 타임아웃됩니다(30초·60초 모두 실패한 사례). 반드시 위처럼 파일로 리다이렉트한 뒤 `read_file` 도구로 읽습니다. 타임아웃나면 같은 방식으로 재시도하지 말고 이 방식으로 전환합니다. 자세한 규칙은 아래 "출력 캡처 규칙"을 참조합니다.
- 가이드 끝부분에 상세 명령/플래그를 위한 참조 목록이 있습니다. 필요할 때 해당 참조를 로드합니다.
- `agent-browser skills get core --full`은 모든 참조를 한 번에 로드할 때만 사용합니다. 크기가 수 배 더 큽니다. 이 경우에도 파일 리다이렉트 방식을 사용합니다.
- CLI가 설치된 버전에 맞는 스킬 내용을 제공합니다. 이 stub 파일은 릴리스 사이에 바뀌지 않으므로, 항상 `skills get core`로 최신 내용을 가져옵니다.
- `--help`는 건강 확인에 쓰지 않습니다. 이 환경에서 `--help`가 타임아웃난 사례가 있습니다. 버전 확인은 `--version`, 가이드는 `skills get core`(파일 리다이렉트) / `skills list`를 사용합니다.
- 작업이 끝나면 임시로 만든 `core_guide.txt`는 삭제합니다.

## 세션 사용법 (이 환경 필수)

- `run_shell` 호출마다 새 cmd 프로세스가 뜨므로 `export AGENT_BROWSER_SESSION=...` 같은 환경변수 설정은 다음 호출에 유지되지 않습니다. **매 명령마다 `--session <id>`를 명시**합니다.
- 세션 id는 작업 시작 시 한 번만 발급해 기록하고 재사용합니다.

```text
agent-browser session id --scope worktree --prefix task
agent-browser --session <id> open <url>
agent-browser --session <id> --headed open <url>   # headed 모드 (창 표시)
agent-browser --session <id> get url
```

- headed 모드: `--headed`는 전역 플래그이므로 서브커맨드 앞에 둡니다 (`--session <id> --headed open <url>`). headed 세션은 기본 idle timeout(1시간) 면제 대상입니다.
- 세션 상태 파일은 `%USERPROFILE%\.agent-browser\<session>.pid` / `.port` / `.target`에 있습니다. 멈춤 진단 시 이 파일들을 확인합니다.
- **`agent-browser` 명령은 절대 병렬로 보내지 않습니다.** `run_shell`을 여러 개 동시에 호출하면 데몬/세션 파일 경합으로 타임아웃이나 `WinError 5`(액세스 거부)가 발생할 수 있습니다. 항상 하나씩 순차 실행합니다.
- 타임아웃 기준: 첫 `open`(데몬+Chrome 기동)은 90초, 나머지 명령은 20~30초로 짧게 잡습니다. 타임아웃이 나면 같은 명령을 재시도하지 말고 아래 진단 절차로 전환합니다. 타임아웃된 클라이언트 프로세스가 남아 있을 수 있어 재시도가 잠금을 악화시킵니다.

## 출력 캡처 규칙 (이 환경 필수)

- 대용량 출력 명령(`skills get core`, `skills get core --full`, 전체 `snapshot`, 전체 `read`)은 stdout으로 직접 캡처하지 않습니다. `> 파일.txt 2>&1`로 리다이렉트한 뒤 `read_file`로 읽습니다. 실제로 `skills get core` 직접 캡처는 30초·60초 타임아웃이 반복됐고, 파일 리다이렉트로는 즉시 완료됐습니다. 작은 출력(`--version`, `skills list`, `get url`, `get title`)은 직접 캡처해도 됩니다.
- `run_shell`에서 `|` 파이프 조합을 쓰지 않습니다. `findstr ... | findstr ...` 조합이 타임아웃된 사례가 있습니다. 파일 내용 검색은 `read_file`/`search_text` 도구를 쓰고, 명령 연결이 필요하면 `&` 또는 `&&`를 사용합니다.
- 타임아웃 시 순서: ① `tasklist`로 잔여 `agent-browser.exe` 프로세스 확인 ② 출력 방식(리다이렉트) 또는 명령 자체를 바꿉니다. 같은 명령을 같은 방식으로 재시도하지 않습니다.

## 작업 절차

1. 설치를 확인합니다. `agent-browser --version`으로 실행 가능 여부와 버전을 확인합니다. 없으면 위 설치 명령을 안내/실행합니다.
2. 어떤 명령도 실행하기 전에 `agent-browser skills get core > core_guide.txt 2>&1`로 가이드를 파일에 저장하고 `read_file`로 읽습니다(stdout 직접 캡처 금지 — 위 "출력 캡처 규칙" 참조). 그 지침을 따릅니다.
3. 세션 id를 발급받아 기록합니다. 이후 모든 명령에 `--session <id>`를 붙입니다.
4. 작업 유형을 파악합니다. 브라우저 웹 페이지 범위를 벗어나면 아래 specialized skill 중 맞는 것을 로드합니다.
5. `run_shell` 도구로 `agent-browser` 명령을 **하나씩 순차적으로** 실행합니다.
   - Windows(cmd) 환경에서는 `;`를 구분자로 쓰지 않습니다. 명령은 한 번에 하나씩 실행하고, 연결이 필요하면 `&&`를 사용합니다.
   - 예: `agent-browser --session <id> get url`
6. 요소 조작은 snapshot `@eN` 참조를 우선하되, 무거운 페이지에서는 아래 전략을 따릅니다. 스냅샷이 바뀌면 참조를 다시 확인합니다.
7. 작업 후에는 스냅샷/스크린샷 등 `core` 가이드의 검증 방법으로 결과를 확인하고, 확인한 내용만 보고합니다.

## 무거운 페이지 전략 (네이버 등)

네이버 메인/검색처럼 요소가 많고 광고·타이머로 DOM이 계속 바뀌는 페이지는 전체 `snapshot`과 전체 `read`, `document.body.innerText` 전체 추출이 끝나지 않고 타임아웃납니다. 실제로 이 환경에서 `snapshot -i -c`(깊이 제한 포함), `read` 전체, `body.innerText` 추출이 반복 타임아웃됐고, 반면 `get url`, `tab`, `eval "document.title"`, `read --outline`은 즉시 응답했습니다.

- **전체 snapshot을 첫 단계로 쓰지 않습니다.** 순서: `get url` → `read --outline` → 필요한 부분만 targeted 추출.
- snapshot이 필요하면 범위를 좁힙니다: `snapshot -i -c -d 3 -s "<CSS selector>"`. 그래도 타임아웃되면 snapshot을 포기하고 `find role/text/label` 또는 CSS 셀렉터(`click "#id"`, `fill "#query" "..."`)로 전환합니다. **snapshot 타임아웃을 같은 방식으로 재시도하지 않습니다.**
- `read` 전체를 쓰지 않습니다. `read --outline`으로 구조를 먼저 파악하고, 본문이 필요하면 `--filter <text>`로 좁힙니다.
- `eval`로 전체 본문 텍스트를 가져오지 않습니다. 특정 컨테이너의 링크/텍스트만 slice해서 가져옵니다. 예: `Array.from(document.querySelectorAll('a')).slice(0,20).map(...)`
- 복잡한 JS는 cmd 인용이 깨지기 쉽습니다. 단순 표현식만 인라인 `eval`로 쓰고, 복잡하면 `eval -b <base64>` 또는 Python 스크립트 파일을 경유합니다.
- 네이버 검색 플레이북:
  1. `open https://www.naver.com` (타임아웃 90초)
  2. `get url`로 열렸는지 확인
  3. `fill "#query" "<검색어>"` → `press Enter` → `wait --load networkidle`
  4. `read --outline`으로 결과 구조 확인 후, `eval`로 결과 링크/제목만 targeted 추출

## 멈춤 진단/복구

명령이 타임아웃나거나 결과가 안 돌아오면 설치 실패로 단정하지 말고 아래 순서로 진단합니다.

1. `agent-browser --version` (타임아웃 15초) — CLI 자체가 응답하는지 확인합니다.
2. 세션 파일 확인: `type "%USERPROFILE%\.agent-browser\<session>.pid"`, `.port`, `.target` — 데몬 PID/포트/현재 URL을 확인합니다.
3. `tasklist /FI "PID eq <pid>"`와 `netstat -ano | findstr <port>` — 데몬이 살아 있고 LISTENING 중인지 확인합니다.
4. 가벼운 명령으로 응답성 테스트 (순차, 각 20초): `get url` → `tab` → `eval "document.title"`.
5. 판단:
   - 가벼운 명령은 응답하는데 snapshot/read만 타임아웃 → **페이지가 무거운 문제**입니다. 데몬을 죽이지 말고 무거운 페이지 전략으로 전환합니다.
   - 대용량 출력 명령(`skills get core` 등)만 타임아웃되고 `--version`/`skills list`는 정상 → **stdout 캡처 문제**입니다. 데몬 문제가 아니므로, 파일 리다이렉트 방식으로 전환합니다.
   - 가벼운 명령까지 타임아웃 → 세션/데몬 문제입니다. 복구 절차를 따릅니다.
6. 복구: `agent-browser --session <id> close` 후 새 세션 id를 발급받아 처음부터 다시 시작합니다. 타임아웃된 클라이언트 프로세스가 남아 있으면 `tasklist`로 확인한 뒤 정리하고, 같은 세션을 재사용하지 않습니다.
7. `WinError 5`(액세스 거부)가 나면 병렬 실행이나 남은 클라이언트 프로세스의 잠금을 의심합니다. 순차 실행으로 전환하고 프로세스 상태를 확인합니다.

## Specialized skills

작업이 일반 웹 페이지를 벗어날 때 로드합니다.

```text
agent-browser skills get electron            # Electron 데스크톱 앱 (VS Code, Slack, Discord, Figma, ...)
agent-browser skills get slack               # Slack 워크스페이스 자동화
agent-browser skills get dogfood             # 탐색적 테스트 / QA / 버그 헌트
agent-browser skills get derive-client       # HAR을 녹화해 사이트용 독립 API 클라이언트 도출
agent-browser skills get webmcp-gen          # 페이지용 WebMCP 도구 구축 및 검증
agent-browser skills get modern-web-guidance # Modern Web Guidance 적용 후 페이지 검증
agent-browser skills get vercel-sandbox      # Vercel Sandbox microVM 내 agent-browser
agent-browser skills get vercel              # 보호된 Vercel 배포 및 플래그 오버라이드
agent-browser skills get agentcore           # AWS Bedrock AgentCore 클라우드 브라우저
```

설치된 버전에 있는 전체 목록은 다음으로 확인합니다.

```text
agent-browser skills list
```

## 특징

- Node.js 래퍼가 아닌 빠른 네이티브 Rust CLI
- 어떤 AI 에이전트(Cursor, Claude Code, Codex, Continue, Windsurf 등)와도 동작
- Playwright/Puppeteer 의존성 없이 CDP로 Chrome/Chromium 제어
- 안정적인 상호작용을 위한 accessibility-tree 스냅샷과 요소 참조
- 세션, 인증 볼트(authentication vault), 상태 영속성, 비디오 녹화
- Electron 앱, Slack, 탐색적 테스트, 클라우드 제공자용 specialized skill

## 규칙

- `agent-browser skills get core`를 로드하기 전에 다른 `agent-browser` 명령을 실행하지 않습니다. 단, 설치 확인(`--version`)과 `skills list`는 예외로 합니다.
- `core --full`은 모든 참조가 실제로 필요할 때만 사용합니다.
- `agent-browser` 명령을 병렬로 실행하지 않습니다. 항상 순차 실행합니다.
- 매 명령에 `--session <id>`를 명시합니다. 환경변수에 의존하지 않습니다.
- 대용량 출력은 파일로 리다이렉트해 `read_file`로 읽습니다. stdout 직접 캡처 타임아웃을 같은 방식으로 재시도하지 않습니다.
- `run_shell`에서 `|` 파이프를 쓰지 않습니다. 파일 확인은 `read_file`/`search_text` 도구로 합니다.
- snapshot/read 전체를 무거운 페이지의 첫 단계로 쓰지 않습니다. 타임아웃되면 재시도하지 말고 targeted 추출로 전환합니다.
- 로그인 정보나 비밀값을 출력/기록하지 않습니다. 인증은 CLI의 인증 볼트/세션 기능을 사용합니다.
- 확인하지 않은 페이지 상태나 결과를 추측하지 않습니다. 스냅샷/스크린샷으로 확인한 것만 보고합니다.

## 검증 방법

- `agent-browser --version` → 버전이 출력되는지 확인합니다.
- `agent-browser skills list` → 사용 가능한 스킬 목록이 출력되는지 확인합니다.
- `agent-browser skills get core > core_guide.txt 2>&1` → 파일이 생성되고 `read_file`로 읽히는지 확인합니다. (stdout 직접 캡처는 이 환경에서 타임아웃되므로 검증에도 쓰지 않습니다.)
- 보조 스크립트 `script/check_agent_browser.py`를 실행해 위 세 가지를 한 번에 확인할 수 있습니다. 각 명령에 타임아웃이 걸려 있어 멈추면 실패로 보고합니다.
- 이 스킬이 등록되었는지는 `load_skill`로 `agent-browser`를 불러와 확인합니다.
