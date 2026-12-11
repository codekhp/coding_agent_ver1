"""숫자 사이(양 끝 포함) 소수 개수를 구하는 스크립트.

사용법:
    python count_primes.py <a> <b>
    python count_primes.py 2 10

순서가 바뀌어 있어도 상관없습니다. 구간이 작으면 찾은 소수 목록과
개수를 함께 출력합니다.
"""
from __future__ import annotations

import sys


def count_primes_between(a: int, b: int) -> int:
    lo, hi = min(a, b), max(a, b)
    if hi < 2:
        return 0
    lo = max(lo, 2)

    # 에라토스테네스의 체
    is_prime = bytearray(b"\x01") * (hi + 1)
    is_prime[0:2] = b"\x00\x00"
    for i in range(2, int(hi ** 0.5) + 1):
        if is_prime[i]:
            step = i
            start = i * i
            is_prime[start:hi + 1:step] = b"\x00" * ((hi - start) // step + 1)
    return sum(is_prime[lo:hi + 1])


def primes_between(a: int, b: int) -> list[int]:
    lo, hi = min(a, b), max(a, b)
    if hi < 2:
        return []
    lo = max(lo, 2)

    is_prime = bytearray(b"\x01") * (hi + 1)
    is_prime[0:2] = b"\x00\x00"
    for i in range(2, int(hi ** 0.5) + 1):
        if is_prime[i]:
            step = i
            start = i * i
            is_prime[start:hi + 1:step] = b"\x00" * ((hi - start) // step + 1)
    return [n for n in range(lo, hi + 1) if is_prime[n]]


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("사용법: python count_primes.py <a> <b>", file=sys.stderr)
        return 2
    try:
        a, b = int(argv[1]), int(argv[2])
    except ValueError:
        print("오류: 두 인수는 모두 정수여야 합니다.", file=sys.stderr)
        return 2

    primes = primes_between(a, b)
    lo, hi = min(a, b), max(a, b)
    if hi - lo <= 100:
        print(f"{lo}와 {hi} 사이 소수: {', '.join(map(str, primes)) or '없음'}")
    print(f"{lo}와 {hi} 사이 소수 개수: {len(primes)}개")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
