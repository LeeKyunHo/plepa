"""
plepa_engine.folder_env
폴더마다 다른 값(이름, 화면 포트, 파이썬 위치)을 루트의 folder.env에서 읽습니다.

폴더를 복사해도 포트·쿠키·임시 파일이 원래 폴더와 부딪히지 않게 하려는 파일입니다.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict

ROOT_DIR = Path(__file__).resolve().parent.parent
FILE_NAME = "folder.env"
_DEFAULTS = {"PLEPA_FOLDER": "plepa", "PLEPA_PORT": "8080", "PLEPA_PYTHON": ""}


def read_folder_env(root: Path = ROOT_DIR) -> Dict[str, str]:
    """folder.env의 값. 파일이나 항목이 없으면 원래 폴더의 기본값을 씁니다."""
    values = dict(_DEFAULTS)
    path = root / FILE_NAME
    if path.is_file():
        for line in path.read_text(encoding="utf-8-sig").splitlines():
            key, sep, value = line.partition("=")
            if sep and key.strip() in values and value.strip():
                values[key.strip()] = value.strip()
    return values


def folder_port(root: Path = ROOT_DIR) -> int:
    raw = read_folder_env(root)["PLEPA_PORT"]
    if not raw.isdigit() or not 1024 <= int(raw) <= 65535:
        raise ValueError(f"{FILE_NAME}의 PLEPA_PORT는 1024~65535 사이의 숫자여야 합니다: {raw}")
    return int(raw)


def folder_python(root: Path = ROOT_DIR) -> Path:
    """이 폴더에서 쓸 파이썬: 자체 .venv, folder.env에 적은 파이썬, 지금 실행 중인 파이썬 순서."""
    candidates = [root / ".venv" / "Scripts" / "python.exe"]
    declared = read_folder_env(root)["PLEPA_PYTHON"]
    if declared:
        candidates.append(root / declared.replace("\\", "/"))
    return next((p.resolve() for p in candidates if p.is_file()), Path(sys.executable))


FOLDER_NAME = read_folder_env()["PLEPA_FOLDER"]
GUI_PORT = folder_port()
