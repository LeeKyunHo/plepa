"""
plepa_engine.multi_character
다인 포즈인지 가려내고, 여러 명을 함께 그릴 때 쓸 캐릭터별 외형 문구를 뽑습니다.
"""

from __future__ import annotations

import re
from typing import Any

from plepa_engine.models import CharacterConfig
from plepa_engine.pipeline.tags import _strip_tags_preserving_parens, balance_parens
from plepa_engine.prompt_builder import strip_sdxl_outfit_tags

_EXPRESSION_STRIP_RE = re.compile(
    r",?\s*\b(?:cool calm expression|calm expression|gentle smile|soft smile|expressionless)\b",
    flags=re.IGNORECASE,
)


def _clean_comma_list(text: str) -> str:
    text = re.sub(r"\(\s*,\s*", "(", text)
    text = re.sub(r",\s*,+", ", ", text)
    text = re.sub(r"\s*,\s*", ", ", text).strip().strip(",")
    text = re.sub(r",?\s*BREAK\s*,?", " BREAK ", text).strip()
    return balance_parens(text)


def extract_character_traits(char: CharacterConfig, *, nude: bool = True) -> str:
    """캐릭터 설정에서 품질 헤더·1girl·1boy·solo·고정 표정을 제거한 외형(헤어/눈/체형/의상) 태그를 추출합니다."""
    if nude:
        raw = (getattr(char, "sdxl_nude_positive", None) or "").strip()
        if not raw:
            raw = strip_sdxl_outfit_tags(char.sdxl_positive or "")
    else:
        raw = (char.sdxl_positive or "").strip()

    if " BREAK " in raw:
        _, body = raw.split(" BREAK ", 1)
    else:
        body = raw
    body = _strip_tags_preserving_parens(body, r"\b(?:1girl|1boy|solo)\b")
    body = _EXPRESSION_STRIP_RE.sub("", body)
    return _clean_comma_list(body)


def is_multi_char_pose(pose: Any) -> bool:
    """포즈 DB flags에 multi_char=True가 지정된 다인 전용 포즈인지 반환합니다."""
    flags = getattr(pose, "flags", None)
    return bool(isinstance(flags, dict) and flags.get("multi_char"))
