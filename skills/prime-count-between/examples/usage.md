# 사용 예: prime-count-between

`script/count_primes.py`의 `count_primes_between(a, b)` 함수를 사용하는 예입니다.

```python
print(count_primes_between(2, 10))   # 4  (2, 3, 5, 7)
print(count_primes_between(10, 2))   # 4  (순서 무관)
print(count_primes_between(1, 1))    # 0
print(count_primes_between(2, 2))    # 1
```

커맨드라인으로도 실행할 수 있습니다.

```text
$ python script/count_primes.py 2 10
2와 10 사이 소수: 2, 3, 5, 7
2와 10 사이 소수 개수: 4개
```

## 검증용 assert

```python
assert count_primes_between(2, 10) == 4
assert count_primes_between(10, 2) == 4
assert count_primes_between(1, 1) == 0
assert count_primes_between(2, 2) == 1
assert count_primes_between(1, 100) == 25
assert count_primes_between(1, 1000) == 168
print("OK")
```

## 응답 예시

- `2와 10 사이 소수: 2, 3, 5, 7 → 총 4개`
- `1과 100 사이 소수 개수: 25개`
