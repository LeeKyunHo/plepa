"""
tests/test_requirements.py
설치 목록이 새 환경에서 깨지지 않는지 검증하는 회귀 테스트.
"""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _names(filename: str) -> set[str]:
    lines = (ROOT / filename).read_text(encoding="ascii").splitlines()  # 비ASCII 문자가 있으면 cp949 환경의 pip이 실패
    return {re.split(r"[<>=!~\[; ]", s, maxsplit=1)[0].lower() for s in map(str.strip, lines) if s and s[0] not in "#-"}


def test_runtime_requirements_are_complete():
    required = {"websocket-client", "pillow", "pydantic", "nicegui", "dghs-imgutils", "onnxruntime", "numpy", "psutil"}
    assert required <= _names("requirements.txt")


def test_dev_requirements_extend_runtime():
    assert "-r requirements.txt" in (ROOT / "requirements-dev.txt").read_text(encoding="ascii")
    assert "pytest" in _names("requirements-dev.txt")
