"""SKILL.md 파일 로더.

스킬 폴더 구조:

    skills/<이름>/
    ├── SKILL.md     # 스킬 지침 본문 (YAML frontmatter: name/description/allowed-tools)
    ├── script/      # 스킬 보조 스크립트 파일들
    └── examples/    # 스킬 사용 예제/참고 파일들

YAML 의존성을 피하기 위해 단순 `key: value` 파서를 사용한다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

FRONTMATTER_RE = re.compile(r"\A---\s*\n(.*?)\n---\s*\n?", re.S)
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
MAX_BODY_CHARS = 30000


@dataclass
class Skill:
    name: str
    description: str
    path: Path
    body: str
    allowed_tools: list[str] = None  # type: ignore[assignment]

    def __post_init__(self) -> None:
        if self.allowed_tools is None:
            self.allowed_tools = []

    @property
    def root(self) -> Path:
        """스킬 폴더 (SKILL.md가 있는 디렉터리)."""
        return self.path.parent

    @property
    def script_dir(self) -> Path:
        return self.root / "script"

    @property
    def examples_dir(self) -> Path:
        return self.root / "examples"

    def _bundle_files(self, directory: Path) -> list[Path]:
        if not directory.is_dir():
            return []
        return sorted(p for p in directory.rglob("*") if p.is_file())

    def script_files(self) -> list[Path]:
        return self._bundle_files(self.script_dir)

    def example_files(self) -> list[Path]:
        return self._bundle_files(self.examples_dir)


def _parse_frontmatter(block: str) -> dict[str, str]:
    data: dict[str, str] = {}
    for line in block.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or ":" not in stripped:
            continue
        key, _, value = stripped.partition(":")
        key = key.strip().lower()
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1]
        data[key] = value
    return data


def parse_skill(path: Path) -> Skill | None:
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None
    match = FRONTMATTER_RE.match(text)
    meta = _parse_frontmatter(match.group(1)) if match else {}
    body = text[match.end():] if match else text
    name = meta.get("name") or path.parent.name
    description = meta.get("description") or ""
    if not description:
        description = body.strip().splitlines()[0][:120] if body.strip() else ""
    if not NAME_RE.match(name):
        name = path.parent.name.lower().replace(" ", "-")
    allowed = [item.strip() for item in re.split(r"[,\s]+", meta.get("allowed-tools", "")) if item.strip()]
    return Skill(name=name, description=description, path=path, body=body.strip(), allowed_tools=allowed)


def load_skills(dirs: list[Path]) -> list[Skill]:
    skills: list[Skill] = []
    seen: set[str] = set()
    for directory in dirs:
        if not directory.is_dir():
            continue
        for skill_file in sorted(directory.glob("*/SKILL.md")):
            skill = parse_skill(skill_file)
            if skill is None or skill.name in seen:
                continue
            seen.add(skill.name)
            skills.append(skill)
    return skills


def find_skill(name: str, skills: list[Skill]) -> Skill | None:
    lowered = name.strip().lower()
    for skill in skills:
        if skill.name.lower() == lowered:
            return skill
    for skill in skills:
        if lowered in skill.name.lower():
            return skill
    return None


def load_skill_body(skill: Skill, max_chars: int = MAX_BODY_CHARS) -> str:
    body = skill.body
    if len(body) > max_chars:
        return body[:max_chars] + f"\n\n...[스킬 본문이 {len(body)}자로 잘려 {max_chars}자만 표시됩니다]"
    return body
