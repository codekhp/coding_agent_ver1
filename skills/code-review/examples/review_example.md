# 리뷰 출력 예시

```markdown
## 치명

- `auth/login.py:42` — 비밀번호를 평문으로 로그에 남깁니다.
  토큰/비밀번호는 로그에 기록하지 않도록 제거하고, 필요하면 해시 앞부분만 기록하세요.

## 중요

- `api/users.py:108` — `user_id`가 None일 때 예외가 발생합니다.
  호출부에서 검증하거나 기본값을 처리하세요.

## 경미

- `utils/parse.py:15` — 함수 이름 `get_data`가 실제 동작(파싱)보다 넓습니다.
  `parse_config`처럼 구체적인 이름을 권장합니다.

## 점검 범위

- `auth/login.py`, `api/users.py`, `utils/parse.py`와 관련 테스트를 확인했습니다.
- 테스트 실행은 하지 않았습니다.
```
