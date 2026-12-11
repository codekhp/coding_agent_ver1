#!/usr/bin/env python3
"""agent-browser 설치 및 스킬 목록 확인 스크립트.

사용법:
    python script/check_agent_browser.py

각 명령에 타임아웃을 걸어, 멈추면 무한 대기 대신 실패로 보고합니다.
대용량 출력(skills get core)은 stdout 직접 캡처가 이 환경에서 타임아웃되므로
파일로 리다이렉트해 읽습니다.
"""
import subprocess
import sys

TIMEOUT_SEC = 20
CORE_GUIDE_PATH = "core_guide.txt"


def run(cmd: str) -> int:
    print(f"$ {cmd}")
    try:
        result = subprocess.run(
            cmd, shell=True, text=True, capture_output=True, timeout=TIMEOUT_SEC
        )
    except subprocess.TimeoutExpired:
        print(f"TIMEOUT after {TIMEOUT_SEC}s: {cmd}\n", file=sys.stderr)
        return 124
    if result.stdout:
        print(result.stdout.strip())
    if result.stderr:
        print(result.stderr.strip(), file=sys.stderr)
    print(f"exit={result.returncode}\n")
    return result.returncode


def check_core_guide() -> int:
    """skills get core를 파일로 리다이렉트해 가이드가 로드되는지 확인합니다."""
    cmd = f"agent-browser skills get core > {CORE_GUIDE_PATH} 2>&1"
    print(f"$ {cmd}")
    try:
        result = subprocess.run(
            cmd, shell=True, text=True, capture_output=True, timeout=TIMEOUT_SEC
        )
    except subprocess.TimeoutExpired:
        print(f"TIMEOUT after {TIMEOUT_SEC}s: {cmd}\n", file=sys.stderr)
        return 124
    if result.returncode != 0:
        print(f"exit={result.returncode}\n")
        return result.returncode
    try:
        with open(CORE_GUIDE_PATH, encoding="utf-8", errors="replace") as f:
            content = f.read()
    except OSError as e:
        print(f"core guide file read failed: {e}\n", file=sys.stderr)
        return 1
    if "agent-browser core" not in content:
        print("core guide content check failed\n", file=sys.stderr)
        return 1
    print(f"core guide OK ({len(content)} chars)\n")
    return 0


def main() -> int:
    codes = [
        run("agent-browser --version"),
        run("agent-browser skills list"),
        check_core_guide(),
    ]
    return 0 if all(c == 0 for c in codes) else 1


if __name__ == "__main__":
    raise SystemExit(main())
