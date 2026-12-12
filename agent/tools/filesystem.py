"""작업 공간 내부의 파일 조작 도구."""
from __future__ import annotations

import fnmatch
import os
import re
from pathlib import Path
from typing import Any

from ..config import PROJECT_ROOT, Config  # noqa: F401  (설정 타입 참조용)
from .registry import Tool

SKIP_DIRS = {".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build", ".mypy_cache", ".pytest_cache", ".ruff_cache"}
MAX_READ_BYTES = 512_000
MAX_SEARCH_HITS = 60
DEFAULT_READ_LINES = 400


def _allowed_roots(workspace: Path, execution_root: Path | None = None) -> list[Path]:
    roots = [Path(workspace).resolve()]
    root = (Path(execution_root) if execution_root is not None else PROJECT_ROOT).resolve()
    if root not in roots:
        roots.append(root)
    return roots


def safe_path(raw: str, workspace: Path, execution_root: Path | None = None) -> Path:
    roots = _allowed_roots(workspace, execution_root)
    candidate = Path(raw).expanduser()
    if not candidate.is_absolute():
        candidate = roots[0] / candidate
    resolved = candidate.resolve()
    for root in roots:
        try:
            resolved.relative_to(root)
            return resolved
        except ValueError:
            continue
    roots_text = ", ".join(str(root) for root in roots)
    raise ValueError(f"허용된 루트({roots_text}) 밖의 경로에는 접근할 수 없습니다: {raw}")


def _binary(data: bytes) -> bool:
    return b"\x00" in data[:1024]


def create_filesystem_tools(
    workspace: Path,
    config: Config | None = None,
    execution_root: Path | None = None,
) -> list[Tool]:
    workspace = workspace.resolve()
    execution_root = (Path(execution_root) if execution_root is not None else PROJECT_ROOT).resolve()

    def read_file(path: str, offset: int = 0, limit: int = DEFAULT_READ_LINES) -> str:
        """지정한 파일의 특정 줄 범위를 읽습니다. offset은 0부터 시작하는 줄 번호입니다."""
        try:
            target = safe_path(path, workspace, execution_root)
        except ValueError as exc:
            return f"오류: {exc}"
        if not target.is_file():
            return f"오류: 파일이 존재하지 않습니다: {path}"
        try:
            data = target.read_bytes()
        except OSError as exc:
            return f"오류: 파일을 읽을 수 없습니다: {exc}"
        if _binary(data):
            return f"오류: 바이너리 파일로 보입니다: {path}"
        text = data.decode("utf-8", "replace")
        lines = text.splitlines()
        offset = max(0, int(offset))
        limit = max(1, min(int(limit), 2000))
        selected = lines[offset:offset + limit]
        if not selected:
            return f"(파일 끝: {path}, 총 {len(lines)}줄)"
        start = offset + 1
        numbered = [f"{start + i:>6}\t{line}" for i, line in enumerate(selected)]
        header = f"--- {path} (줄 {start}-{start + len(selected) - 1}/{len(lines)}) ---"
        return header + "\n" + "\n".join(numbered)

    def write_file(path: str, content: str) -> str:
        """파일을 생성하거나 전체 내용을 덮어씁니다. 디렉터리가 없으면 자동으로 생성합니다."""
        try:
            target = safe_path(path, workspace, execution_root)
        except ValueError as exc:
            return f"오류: {exc}"
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        except OSError as exc:
            return f"오류: 파일을 쓸 수 없습니다: {exc}"
        lines = content.count("\n") + 1
        return f"저장 완료: {path} ({lines}줄, {len(content)}자)"

    def list_directory(path: str = ".", depth: int = 2, cancel_event=None) -> str:
        """디렉터리 구조를 깊이 제한적으로 표시합니다. depth=1이면 바로 아래 항목만 나열합니다."""
        try:
            target = safe_path(path, workspace, execution_root)
        except ValueError as exc:
            return f"오류: {exc}"
        if not target.is_dir():
            return f"오류: 디렉터리가 존재하지 않습니다: {path}"
        depth = max(1, int(depth))
        lines: list[str] = []
        lines.append(f"{path}/")
        base_depth = len(target.parts)
        try:
            for root, dirs, files in os.walk(target):
                if cancel_event is not None and cancel_event.is_set():
                    return "[중단됨] 사용자가 실행을 중단했습니다."
                current = Path(root)
                level = len(current.parts) - base_depth
                if level >= depth:
                    dirs[:] = []
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
                indent = "  " * level
                for name in sorted(files):
                    if name.startswith("."):
                        continue
                    lines.append(f"{indent}{name}")
                if level + 1 < depth:
                    for name in sorted(dirs):
                        if name in SKIP_DIRS:
                            continue
                        lines.append(f"{indent}{name}/")
        except OSError as exc:
            return f"오류: 디렉터리를 읽을 수 없습니다: {exc}"
        return "\n".join(lines[:500])

    def search_text(query: str, path: str = ".", glob: str = "*", cancel_event=None) -> str:
        """작업 공간 내 텍스트 파일에서 정규식(또는 일반 문자열)을 검색하고 파일 경로와 줄 번호를 반환합니다."""
        if not query.strip():
            return "오류: 검색어가 비어 있습니다."
        try:
            target = safe_path(path, workspace, execution_root)
        except ValueError as exc:
            return f"오류: {exc}"
        if target.is_file() and not target.is_dir() and glob != "*":
            return f"오류: 파일 경로에는 glob 필터를 적용할 수 없습니다."
        try:
            pattern = re.compile(query)
        except re.error:
            pattern = re.compile(re.escape(query))
        hits: list[str] = []
        truncated = False
        if target.is_file():
            candidates = [target]
        else:
            candidates = []
            try:
                for root, dirs, files in os.walk(target):
                    if cancel_event is not None and cancel_event.is_set():
                        return "[중단됨] 사용자가 실행을 중단했습니다."
                    dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and not d.startswith("."))
                    for name in sorted(files):
                        if fnmatch.fnmatch(name, glob):
                            candidates.append(Path(root) / name)
            except OSError as exc:
                return f"오류: 파일을 검색할 수 없습니다: {exc}"
        for file_path in candidates:
            if cancel_event is not None and cancel_event.is_set():
                return "[중단됨] 사용자가 실행을 중단했습니다."
            try:
                if file_path.stat().st_size > 2_000_000:
                    continue
                data = file_path.read_bytes()
            except OSError:
                continue
            if _binary(data):
                continue
            try:
                text = data.decode("utf-8")
            except UnicodeDecodeError:
                text = data.decode("utf-8", "replace")
            for number, line in enumerate(text.splitlines(), start=1):
                if pattern.search(line):
                    rel = file_path.relative_to(workspace) if file_path.is_relative_to(workspace) else file_path
                    hits.append(f"{rel}:{number}: {line.strip()[:220]}")
                    if len(hits) >= MAX_SEARCH_HITS:
                        truncated = True
                        break
            if truncated:
                break
        if not hits:
            return f"'{query}'에 대한 검색 결과가 없습니다."
        header = f"{len(hits)}개 일치"
        if truncated:
            header += f" (최대 {MAX_SEARCH_HITS}개까지만 표시)"
        return header + "\n" + "\n".join(hits)

    return [
        Tool(
            name="read_file",
            description="파일을 읽습니다. 텍스트 파일만 지원하며, 줄 번호와 함께 최대 limit줄까지 반환합니다. 큰 파일은 offset/limit으로 나눠 읽으세요.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "작업 공간 기준 상대 경로 또는 작업 공간/실행 공간 아래의 절대 경로"},
                    "offset": {"type": "integer", "description": "0부터 시작하는 시작 줄 번호 (기본 0)"},
                    "limit": {"type": "integer", "description": "읽을 줄 수 (기본 400, 최대 2000)"},
                },
                "required": ["path"],
            },
            handler=read_file,
        ),
        Tool(
            name="write_file",
            description="파일을 생성하거나 전체 내용을 덮어씁니다. 기존 파일을 덮어쓸 때는 내용을 신중히 확인하세요.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "작업 공간 기준 상대 경로 또는 작업 공간/실행 공간 아래의 절대 경로"},
                    "content": {"type": "string", "description": "파일 전체 내용"},
                },
                "required": ["path", "content"],
            },
            handler=write_file,
        ),
        Tool(
            name="list_directory",
            description="디렉터리 구조를 트리 형태로 표시합니다. node_modules 등 큰 디렉터리는 자동으로 제외됩니다.",
            parameters={
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "작업 공간 기준 상대 경로 또는 작업 공간/실행 공간 아래의 절대 경로 (기본 '.')"},
                    "depth": {"type": "integer", "description": "표시 깊이 (기본 2)"},
                },
                "required": [],
            },
            handler=list_directory,
        ),
        Tool(
            name="search_text",
            description="텍스트 파일 내용을 정규식 또는 일반 문자열로 검색합니다. 반환되는 파일 경로는 작업 공간 기준 상대 경로이며, 실행 공간이면 절대 경로를 반환합니다.",
            parameters={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "검색할 문자열 또는 정규식"},
                    "path": {"type": "string", "description": "작업 공간 기준 상대 경로 또는 작업 공간/실행 공간 아래의 절대 경로 (기본 '.')"},
                    "glob": {"type": "string", "description": "파일 이름 패턴 (예: '*.py', 기본 '*')"},
                },
                "required": ["query"],
            },
            handler=search_text,
        ),
    ]
