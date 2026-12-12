"""작업공간 경로 정규화 유틸리티."""

from __future__ import annotations

import os
from pathlib import Path


def workspace_key(workspace: str | Path | None) -> str:
    """작업공간 경로를 설정 저장·비교에 쓰는 정규화 키로 변환한다."""
    if not workspace:
        return ""
    raw = str(workspace)
    try:
        path = Path(raw).expanduser().resolve()
    except (OSError, RuntimeError):
        path = Path(raw)
    return os.path.normcase(os.path.normpath(str(path)))
