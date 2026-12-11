---
name: sample-skill
description: 스킬 생성 방식을 보여주는 샘플 스킬 - 사용자가 샘플/예시 스킬을 요청하거나 스킬 구조를 확인할 때 사용합니다.
---

# 샘플 스킬 (Sample Skill)

이 스킬은 스킬 파일이 어떻게 구성되는지 보여주는 예시입니다. 실제 작업에 적용할 때는 아래 절차를 따릅니다.

## 사용 시점
- 사용자가 "샘플 스킬 만들어줘", "예시 스킬 보여줘"처럼 스킬 구조를 확인할 때
- 새 스킬을 만들기 전에 템플릿이 필요할 때

## 폴더 구조

스킬은 스킬 이름 폴더 하나에 다음 파일/폴더를 포함합니다.

```text
skills/<name>/
├── SKILL.md      # 스킬 지침 본문 (frontmatter + 절차)
├── script/       # 스킬 보조 스크립트 파일들
└── examples/     # 사용 예제/참고 파일들
```

- `script/example_script.py`와 `examples/example_output.md`가 실제 예시입니다.
- `create_skill` 도구를 사용하면 `script/`, `examples/` 폴더가 자동 생성되며, `scripts`/`examples` 파라미터로 파일 내용까지 함께 넣을 수 있습니다.

## 작업 절차
1. 사용자의 요청에서 스킬의 목적과 적용 상황을 파악합니다.
2. 스킬 이름을 영문 소문자/숫자/하이픈 슬러그로 정합니다. (예: `code-review`, `daily-report`)
3. `description`에는 "언제 사용하는지"를 한 줄로 명확히 적습니다.
4. 본문(`instructions`)에는 다음을 포함합니다:
   - 사용 시점 (트리거 조건)
   - 단계별 작업 절차
   - 지켜야 할 규칙/금지 사항
   - 완료 후 검증 방법
5. `create_skill` 도구로 스킬을 생성합니다. 스크립트/예제 파일이 있으면 `scripts`/`examples` 파라미터로 함께 전달합니다.
6. 생성 후 `load_skill`로 내용을 다시 불러와 정상 등록되었는지 확인합니다.
7. 사용자에게 스킬 이름과 폴더 구조(`skills/<name>/SKILL.md`, `script/`, `examples/`)를 알립니다.

## 규칙
- 같은 이름의 스킬이 이미 있으면 임의로 덮어쓰지 말고, 사용자에게 덮어쓸지 확인합니다.
- instructions는 모호한 지시가 아니라, 실제로 따라 실행할 수 있는 구체적인 절차로 작성합니다.
- 요청받지 않은 스킬을 추가로 만들지 않습니다.

## 검증 방법
- `load_skill`로 생성된 스킬을 불러와 description과 instructions가 의도대로 저장되었는지 확인합니다.
- 파일이 `skills/sample-skill/SKILL.md` 경로에 존재하는지 확인합니다.
- `skills/sample-skill/script/`와 `skills/sample-skill/examples/` 폴더가 존재하는지 확인합니다.
