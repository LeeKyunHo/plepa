"""
plepa_engine.explorer_windows
이미 열려 있는 윈도우 파일 탐색기 창의 폴더 경로를 조회한다.

배치 생성 완료 후 결과 폴더를 자동으로 열 때, 같은 폴더 창이 이미 있으면 새 창을 또 띄우지 않기 위해 쓴다.
조회에 실패하면(윈도우가 아님, PowerShell 오류·시간 초과) "열려 있지 않음"으로 보고 기존처럼 연다.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import List

_LIST_SCRIPT = (
    "[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
    "foreach ($w in (New-Object -ComObject Shell.Application).Windows()) "
    "{ try { $w.Document.Folder.Self.Path } catch {} }"
)


def list_open_explorer_folders(timeout: float = 5.0) -> List[str]:
    """열려 있는 탐색기 창들의 폴더 경로 목록. 윈도우가 아니거나 조회에 실패하면 빈 목록."""
    if os.name != "nt":
        return []
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", _LIST_SCRIPT],
            capture_output=True, timeout=timeout, check=False,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.SubprocessError):
        return []
    text = out.stdout.decode("utf-8", errors="replace")
    return [line.strip() for line in text.splitlines() if line.strip()]


def _norm(path: str) -> str:
    return os.path.normcase(os.path.normpath(path)).rstrip("\\/")


def is_folder_open_in_explorer(path: Path | str) -> bool:
    """`path` 폴더(파일이면 그 부모 폴더)를 보여 주는 탐색기 창이 이미 있으면 True."""
    target = Path(path)
    try:
        target = target.resolve()
    except OSError:
        pass
    if target.is_file():
        target = target.parent
    want = _norm(str(target))
    return any(_norm(p) == want for p in list_open_explorer_folders())
