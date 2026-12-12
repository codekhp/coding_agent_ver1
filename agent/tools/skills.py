"""스킬 로드/생성 도구 구현."""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from ..config import PROJECT_ROOT
from ..skills import NAME_RE, Skill, find_skill, load_skill_body, load_skills
from .registry import Tool

_SLUG_RE = re.compile(r"[^a-z0-9._-]+")


def _normalize_skill_name(raw: str) -> str:
    value = _SLUG_RE.sub("-", raw.strip().lower())
    return re.sub(r"-+", "-", value).strip("-._")


def _skill_base(skills_dirs: list[Path], workspace: Path) -> Path:
    if skills_dirs:
        return Path(skills_dirs[0]).expanduser().resolve()
    return (PROJECT_ROOT / "skills").resolve()


def _bundle_summary(directory: Path, files: list[Path]) -> str:
    if not files:
        return f"{directory} (파일 없음)"
    names = ", ".join(f.relative_to(directory).as_posix() for f in files)
    return f"{directory} ({names})"


def _render_skill(skill: Skill) -> str:
    allowed = f"\n허용 도구: {', '.join(skill.allowed_tools)}" if skill.allowed_tools else ""
    scripts = _bundle_summary(skill.script_dir, skill.script_files())
    examples = _bundle_summary(skill.examples_dir, skill.example_files())
    return (
        f"# 스킬: {skill.name}\n"
        f"설명: {skill.description}\n"
        f"경로: {skill.path}{allowed}\n"
        f"스크립트 폴더: {scripts}\n"
        f"예제 폴더: {examples}\n\n"
        f"{load_skill_body(skill)}"
    )


def _make_load_skill_tool(provider: Callable[[], list[Skill]]) -> Tool:
    names = ", ".join(skill.name for skill in provider())

    def load_skill(name: str) -> str:
        """스킬의 전체 절차 지침을 불러옵니다."""
        skill = find_skill(name, provider())
        if skill is None:
            available = ", ".join(skill.name for skill in provider())
            return f"오류: 스킬을 찾을 수 없습니다: {name}. 사용 가능: {available or '없음'}"
        return _render_skill(skill)

    description = (
        "에이전트 내장 스킬의 상세 지침을 로드합니다. 스킬은 특정 작업 유형에 대한 "
        "절차적 가이드입니다. 관련 작업이 시작되면 이 도구로 전체 내용을 불러오세요. "
        f"현재 스킬: {names or '없음'}. 새로 만든 스킬도 이름으로 불러올 수 있습니다."
    )
    return Tool(
        name="load_skill",
        description=description,
        parameters={
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": f"스킬 이름 (현재: {names or '없음'})",
                },
            },
            "required": ["name"],
        },
        handler=load_skill,
    )


def create_load_skill_tool(skills_dirs: list[Path]) -> Tool:
    return _make_load_skill_tool(lambda: load_skills(skills_dirs))


def create_skill_tool(skills: list[Skill]) -> Tool:
    return _make_load_skill_tool(lambda: skills)


def create_skill_creator_tool(skills_dirs: list[Path], workspace: Path) -> Tool:
    base = _skill_base(skills_dirs, workspace)

    def create_skill(
        name: str,
        description: str,
        instructions: str,
        allowed_tools: list[str] | str | None = None,
        overwrite: bool = False,
        scripts: dict[str, str] | None = None,
        examples: dict[str, str] | None = None,
    ) -> str:
        slug = _normalize_skill_name(name)
        if not slug or not NAME_RE.match(slug):
            return (
                "오류: 스킬 이름은 영문 소문자/숫자로 시작하는 1~64자의 "
                "소문자, 숫자, '.', '_', '-' 조합이어야 합니다."
            )
        summary = " ".join((description or "").split())
        if not summary:
            return "오류: description(스킬 설명)이 비어 있습니다."
        body = (instructions or "").strip()
        if not body:
            return "오류: instructions(스킬 절차)가 비어 있습니다."

        if isinstance(allowed_tools, str):
            tools = [item for item in re.split(r"[,\s]+", allowed_tools) if item]
        elif isinstance(allowed_tools, (list, tuple)):
            tools = [str(item).strip() for item in allowed_tools if str(item).strip()]
        else:
            tools = []

        skill_dir = (base / slug).resolve()
        target = skill_dir / "SKILL.md"
        try:
            target.relative_to(base)
        except ValueError:
            return f"오류: 스킬 경로가 허용 범위를 벗어났습니다: {slug}"
        if target.exists() and not overwrite:
            return (
                f"오류: 이미 스킬이 존재합니다: {slug} ({target}). "
                "덮어쓰려면 overwrite=true를 지정하세요."
            )

        script_dir = skill_dir / "script"
        examples_dir = skill_dir / "examples"

        def validate_bundle(bundle: dict[str, str] | None, dest_dir: Path, label: str) -> str | None:
            if not bundle:
                return None
            if not isinstance(bundle, dict):
                return f"오류: {label}는 '상대 경로: 내용' 딕셔너리여야 합니다."
            for rel in bundle:
                rel_path = Path(str(rel))
                if not rel_path.parts or rel_path.is_absolute() or ".." in rel_path.parts:
                    return f"오류: 허용되지 않는 {label} 파일 경로입니다: {rel}"
                dest = (dest_dir / rel_path).resolve()
                try:
                    dest.relative_to(dest_dir.resolve())
                except ValueError:
                    return f"오류: {label} 파일 경로가 스킬 폴더를 벗어났습니다: {rel}"
            return None

        for bundle, dest_dir, label in (
            (scripts, script_dir, "scripts"),
            (examples, examples_dir, "examples"),
        ):
            error = validate_bundle(bundle, dest_dir, label)
            if error:
                return error

        frontmatter = [f"name: {slug}", f"description: {summary}"]
        if tools:
            frontmatter.append(f"allowed-tools: {', '.join(tools)}")
        content = "---\n" + "\n".join(frontmatter) + "\n---\n\n" + body + "\n"
        skill_dir.mkdir(parents=True, exist_ok=True)
        script_dir.mkdir(parents=True, exist_ok=True)
        examples_dir.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")

        written: list[str] = []
        for bundle, dest_dir in ((scripts, script_dir), (examples, examples_dir)):
            for rel, file_content in (bundle or {}).items():
                dest = dest_dir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_text(str(file_content), encoding="utf-8")
                written.append(dest.relative_to(skill_dir).as_posix())

        try:
            shown = target.relative_to(Path(workspace).expanduser().resolve())
            shown_script = shown.parent / "script"
            shown_examples = shown.parent / "examples"
        except ValueError:
            shown = target
            shown_script = script_dir
            shown_examples = examples_dir
        written_line = f"추가 파일: {', '.join(written)}\n" if written else ""
        return (
            f"스킬 생성 완료: {slug}\n"
            f"경로: {shown}\n"
            f"스크립트 폴더: {shown_script}\n"
            f"예제 폴더: {shown_examples}\n"
            f"{written_line}"
            f"설명: {summary}\n"
            "이제 load_skill 도구로 이 스킬을 불러올 수 있습니다."
        )

    description_text = (
        "새 스킬을 생성합니다. 사용자가 '스킬 만들어줘', '스킬 생성해줘', "
        "'새 스킬을 추가해줘'처럼 스킬 생성을 요청하면 반드시 이 도구를 사용하세요. "
        "skills/<name>/SKILL.md 파일을 만들며 script/examples 폴더도 함께 생성합니다. "
        "폴더 구조는 skills/<name>/{SKILL.md, script/, examples/} 입니다. "
        "name은 영문 소문자/숫자/._- 슬러그입니다. "
        "description에는 언제 사용하는지, instructions에는 실제 작업 절차와 검증 방법을 작성하세요. "
        "스크립트 파일이 필요하면 scripts 파라미터에, 예제 파일이 필요하면 examples 파라미터에 "
        "'script/ 또는 examples/ 기준 상대 경로: 내용' 딕셔너리로 함께 전달하세요."
    )
    return Tool(
        name="create_skill",
        description=description_text,
        parameters={
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "스킬 이름 슬러그 (예: code-review, translation-check)",
                },
                "description": {
                    "type": "string",
                    "description": "스킬을 언제 사용하는지에 대한 한 줄 설명",
                },
                "instructions": {
                    "type": "string",
                    "description": "스킬 본문. 작업 절차, 규칙, 검증 방법을 마크다운으로 작성",
                },
                "allowed_tools": {
                    "type": "array",
                    "items": {"type": "string"},
                    "description": "스킬에서 사용할 도구 이름 목록 (선택)",
                },
                "overwrite": {
                    "type": "boolean",
                    "description": "같은 이름의 스킬이 있을 때 덮어쓸지 여부 (기본 false)",
                },
                "scripts": {
                    "type": "object",
                    "description": "선택. 스킬 폴더의 script/ 아래에 만들 파일들. 키=상대 경로, 값=파일 내용",
                    "additionalProperties": {"type": "string"},
                },
                "examples": {
                    "type": "object",
                    "description": "선택. 스킬 폴더의 examples/ 아래에 만들 파일들. 키=상대 경로, 값=파일 내용",
                    "additionalProperties": {"type": "string"},
                },
            },
            "required": ["name", "description", "instructions"],
        },
        handler=create_skill,
    )
