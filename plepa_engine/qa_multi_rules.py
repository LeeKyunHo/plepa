"""
plepa_engine.qa_multi_rules
다인 구도 전용 Auto-QC 추가 규칙.

프롬프트가 특정 인물(예: 남캐)의 머리를 화면 밖으로 자르라고 지시한 다인 장면에서는,
보여야 할 머리·얼굴 수가 캐릭터 수(expected_girls)와 같아야 합니다. 그보다 많으면
잘려야 할 머리가 보였거나(턱·얼굴 노출), 추가 인물·기생 머리·분열된 인물이 생긴 것입니다.
호출부의 allow_partner_head 설정과 관계없이 프롬프트 지시를 기준으로 판정합니다.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Optional

_OFFSCREEN_HEAD_RE = re.compile(
    r"\b(?:head|face)\s+(?:out\s+of\s+(?:the\s+)?(?:frame|view|shot)|cropped|cut\s+off|off[\s-]?screen)\b"
    r"|\bhead\s+(?:is\s+)?(?:cropped|cut)\s+(?:above|at|by)\b",
    flags=re.IGNORECASE,
)


def prompt_crops_partner_head(prompt: str) -> bool:
    """프롬프트에 인물 머리를 화면 밖으로 자르라는 지시가 있는지 확인합니다."""
    return bool(_OFFSCREEN_HEAD_RE.search(prompt or ""))


def check_offscreen_head_scene(p_text: str, metrics: Dict[str, Any], expected_girls: int) -> Optional[str]:
    """머리 크롭 지시가 있는 다인 장면에서 머리·얼굴 수가 캐릭터 수를 넘으면 불량 사유를 반환합니다."""
    if expected_girls < 2 or not prompt_crops_partner_head(p_text):
        return None
    heads = int(metrics.get("heads", 0) or 0)
    faces = int(metrics.get("faces", 0) or 0)
    if heads > expected_girls:
        return f"다인 씬 화면 밖 지시 인물의 머리 노출 또는 추가 머리 감지 (머리: {heads}개 > {expected_girls}개)"
    if faces > expected_girls:
        return f"다인 씬 화면 밖 지시 인물의 얼굴 노출 또는 추가 얼굴 감지 (얼굴: {faces}개 > {expected_girls}개)"
    return None
