"""
plepa_engine.multi_char_roles
다인 구도에서 캐릭터별 영역 프롬프트(char_roles)에 섞인 상호작용·접촉 문구를 분리합니다.

영역 프롬프트는 화면의 한쪽 직사각형에만 적용됩니다. 그 안에 "친구 손을 잡는다"처럼 상대가 필요한 문구가 있으면,
상대가 영역 밖에 있어도 모델이 영역 안에 상대의 손·팔을 새로 그려 넣습니다(화면 가장자리 유령 팔).
그래서 상호작용 문구는 영역에서 빼고, 전역 장면 프롬프트에 상호작용 서술이 없을 때만 전역으로 옮깁니다.
"""

from __future__ import annotations

import re
from typing import List, Optional, Sequence, Tuple

# 상대 없이도 성립하는 상호 접촉 표현 (문구 자체가 두 사람을 전제)
_MUTUAL = (
    r"holding\s+hands|hand[\s-]?holding|(?:interlock(?:ed|ing)|intertwined|entwined)\s+fingers|"
    r"fingers\s+(?:interlocked|intertwined|entwined)|linked\s+arms|link(?:ed|ing)\s+arms|arm\s+in\s+arm|"
    r"arm\s+hug|hug(?:s|ging)?|embrac(?:e|es|ing)|cuddl(?:e|es|ing)|kiss(?:es|ing)?|"
    r"cheek\s+to\s+cheek|forehead\s+to\s+forehead"
)
# 대상(상대)이 뒤따를 때만 상호작용으로 보는 접촉 동사
_BODY_PART = r"(?:(?:left|right|both|one|other)\s+)?(?:hands?|arms?|fingers?|head)"
_CONTACT = (
    rf"(?:{_BODY_PART}\s+)?"
    r"(?:holding|touching|caressing|stroking|patting|resting|placing|putting|grabbing|pulling|"
    r"wrapp(?:ed|ing)|leaning\s+(?:on|against))"
    rf"|{_BODY_PART}\s+(?:on|around|over)\b"
)
_TARGET_RE = re.compile(
    r"\b(?:friend|friends|his|him|another|another's|other|each\s+other|partner|girl|boy|man|male|them|center|centre)\b",
    flags=re.IGNORECASE,
)
_MUTUAL_RE = re.compile(rf"\b(?:{_MUTUAL})\b", flags=re.IGNORECASE)
_CONTACT_RE = re.compile(rf"\b{_CONTACT}", flags=re.IGNORECASE)
_WEIGHT_TAIL_RE = re.compile(r"(?::\s*\d+(?:\.\d+)?)?\s*\)+\s*$")
_TRAILING_JOINER_RE =re.compile(r"[\s,(]*\b(?:and|while|with|then)\s*$", flags=re.IGNORECASE)


def _interaction_start(chunk: str) -> Optional[int]:
    """쉼표 조각 안에서 상호작용 문구가 시작하는 위치를 반환합니다 (없으면 None)."""
    starts: List[int] = []
    mutual = _MUTUAL_RE.search(chunk)
    if mutual:
        starts.append(mutual.start())
    for m in _CONTACT_RE.finditer(chunk):
        if _TARGET_RE.search(chunk, m.end()):
            starts.append(m.start())
            break
    return min(starts) if starts else None


def _split_chunk(chunk: str) -> Tuple[str, str]:
    """쉼표 조각 1개를 (영역에 남길 부분, 옮길 상호작용 부분)으로 나눕니다."""
    start = _interaction_start(chunk)
    if start is None:
        return chunk, ""
    keep = _TRAILING_JOINER_RE.sub("", chunk[:start]).strip(" ,")
    moved = chunk[start:].strip(" ,")
    if keep.count("(") > keep.count(")"):
        keep = keep.rstrip("( ")
    if moved.count(")") > moved.count("("):
        moved = _WEIGHT_TAIL_RE.sub("", moved).strip(" ,")
    return keep, moved


def split_interaction_role(role: str) -> Tuple[str, List[str]]:
    """영역 프롬프트 1개에서 상호작용 문구를 빼고 (남은 문구, 뺀 문구 목록)을 반환합니다."""
    kept: List[str] = []
    moved: List[str] = []
    for chunk in (c.strip() for c in (role or "").split(",")):
        if not chunk:
            continue
        keep, extracted = _split_chunk(chunk)
        if keep:
            kept.append(keep)
        if extracted:
            moved.append(extracted)
    return ", ".join(kept), moved


def split_interaction_roles(roles: Optional[Sequence[str]]) -> Tuple[Optional[Tuple[str, ...]], List[str]]:
    """char_roles 전체에 split_interaction_role을 적용합니다. roles가 None이면 그대로 돌려줍니다."""
    if roles is None:
        return None, []
    cleaned: List[str] = []
    moved: List[str] = []
    for role in roles:
        keep, extracted = split_interaction_role(role)
        cleaned.append(keep)
        for phrase in extracted:
            if phrase.lower() not in (m.lower() for m in moved):
                moved.append(phrase)
    return tuple(cleaned), moved


def has_interaction(text: str) -> bool:
    """문장에 상호작용·접촉 서술이 이미 있는지 확인합니다."""
    return any(_interaction_start(chunk) is not None for chunk in (text or "").split(","))


def merge_moved_interactions(scene_prompt: str, moved: Sequence[str]) -> str:
    """전역 장면 프롬프트에 상호작용 서술이 없을 때만 영역에서 뺀 문구를 덧붙입니다."""
    if not moved or has_interaction(scene_prompt):
        return scene_prompt
    extra = ", ".join(moved)
    return f"{scene_prompt}, {extra}" if (scene_prompt or "").strip() else extra
