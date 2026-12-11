"""sample-skill의 script/ 폴더에 두는 보조 스크립트 예시.

실제 스킬에서는 이 폴더에 스킬 절차에서 사용하는 실행 스크립트,
검증 스크립트 등을 넣습니다.
"""
from __future__ import annotations

import sys


def greet(name: str) -> str:
    return f"안녕하세요, {name}님!"


def main(argv: list[str]) -> int:
    name = argv[1] if len(argv) > 1 else "세계"
    print(greet(name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
