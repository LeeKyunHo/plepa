"""
plepa_engine.pipeline.scene_class
포즈의 섹션·코드로 땀·열기 연출(steamy) 대상 장면인지 판별한다.

규칙(우선순위 순):
  0. 작품별 포즈 팩 포즈는 명시 필드 scene == "adult"만 True (아래 추측 규칙 우회)
  1. 성인 섹션에 속하면 True
  2. 레거시 예외 코드(038, 039)는 True
  3. 일상 섹션(감정·일상 포즈·일상 이벤트)에 속하면 코드 번호와 무관하게 False
  4. 그 외(섹션 미지정·테마·레거시 이벤트)는 코드 번호 60 이상이면 True
"""

from __future__ import annotations

import re
from typing import Any

from plepa_engine.pipeline.pack_rules import pack_scene

STEAMY_SECTIONS = frozenset({
    "romance", "h_scenes", "special_h", "special_female_h", "scenes_otokonoko",
    "special_otokonoko", "special_otokonoko_h", "adult", "bdsm",
})
DAILY_SECTIONS = frozenset({"emotions", "poses", "daily_events"})
LEGACY_STEAMY_CODES = frozenset({"038", "039"})
STEAMY_CODE_THRESHOLD = 60


def pose_code_number(code: Any) -> int:
    """코드 문자열에서 숫자만 추출해 정수로 반환한다(숫자가 없으면 0)."""
    digits = re.sub(r"\D", "", str(code or ""))
    return int(digits) if digits else 0


def is_steamy_scene(pose: Any) -> bool:
    """포즈가 땀·열기 연출 대상 장면인지 판별한다. 팩 포즈는 명시 scene이 adult일 때만 대상이다."""
    scene = pack_scene(pose)
    if scene is not None:
        return scene == "adult"
    code_str = str(getattr(pose, "code", "") or "").strip()
    section = (getattr(pose, "section", "") or "").strip().lower()
    if section in STEAMY_SECTIONS:
        return True
    if code_str.zfill(3) in LEGACY_STEAMY_CODES:
        return True
    if section in DAILY_SECTIONS:
        return False
    return pose_code_number(code_str) >= STEAMY_CODE_THRESHOLD
