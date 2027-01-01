"""
plepa_engine.pipeline.pack_rules
작품별 포즈 팩 포즈의 명시 필드 조회 헬퍼.

팩 포즈는 PoseEntry.flags["pack"]에 장면·인원·배경·의상·방향·검열 값을 갖는다.
각 엔진 판정부는 이 값이 있으면 그대로 따르고, 없으면(코어 DB 포즈) 기존 추측 규칙을 탄다.
여기 함수들은 값이 없으면 None을 돌려줘 "판정 보류"를 뜻한다. 훅 연결은 설계서 2·3단계에서 한다.
"""

from __future__ import annotations

from typing import Any, Dict, Optional, Tuple

PACK_FLAG_KEY = "pack"


def pack_meta(pose: Any) -> Optional[Dict[str, Any]]:
    """팩 포즈면 명시 필드 딕셔너리, 아니면 None."""
    flags = getattr(pose, "flags", None)
    if not isinstance(flags, dict):
        return None
    meta = flags.get(PACK_FLAG_KEY)
    return meta if isinstance(meta, dict) else None


def is_pack_pose(pose: Any) -> bool:
    return pack_meta(pose) is not None


def _field(pose: Any, name: str) -> Optional[str]:
    meta = pack_meta(pose)
    if meta is None:
        return None
    val = meta.get(name)
    return str(val) if val else None


def pack_scene(pose: Any) -> Optional[str]:
    return _field(pose, "scene")


def pack_people(pose: Any) -> Optional[str]:
    return _field(pose, "people")


def pack_background(pose: Any) -> Optional[str]:
    return _field(pose, "background")


def pack_outfit(pose: Any) -> Optional[str]:
    return _field(pose, "outfit")


def pack_orientation(pose: Any) -> Optional[str]:
    return _field(pose, "orientation")


def pack_censor(pose: Any) -> Optional[str]:
    return _field(pose, "censor")


def pack_stability(pose: Any) -> Optional[str]:
    return _field(pose, "stability")


def pack_characters(pose: Any) -> Optional[Tuple[str, ...]]:
    """팩 포즈의 전용 캐릭터 prefix 목록. 생략(전원 공용)이면 None."""
    meta = pack_meta(pose)
    chars = meta.get("characters") if meta else None
    return tuple(str(c) for c in chars) if chars else None


def pack_allows_character(pose: Any, prefix: Optional[str]) -> bool:
    """팩 포즈가 해당 캐릭터에 허용되는지. characters가 없으면 항상 True."""
    allowed = pack_characters(pose)
    return True if allowed is None else str(prefix or "").lower() in allowed


def pack_is_nude(pose: Any) -> Optional[bool]:
    outfit = pack_outfit(pose)
    return None if outfit is None else outfit == "nude"


class PackOutfitError(ValueError):
    """팩 포즈가 요구하는 의상 칸이 캐릭터에 없을 때."""


def is_custom_outfit_slot(slot: str) -> bool:
    """팩이 정의한 커스텀 칸(default·nude·공용 테마 칸이 아닌 칸)인지 판별한다."""
    from plepa_engine.prompt_builder import DEFAULT_THEME_OUTFITS

    s = (slot or "").lower().strip()
    return bool(s) and s not in ("default", "nude") and s not in DEFAULT_THEME_OUTFITS


def require_pack_outfit(char: Any, pose: Any, slot: str) -> None:
    """팩 포즈의 착의 칸 의상 문구가 비어 있으면 오류를 낸다(팩 모드 전용, 기본 의상 대체 금지)."""
    from plepa_engine.prompt_builder import get_character_outfit_prompt

    if not is_pack_pose(pose) or (slot or "").lower() == "nude":
        return
    if not get_character_outfit_prompt(char, slot):
        prefix = getattr(char, "prefix", "?")
        raise PackOutfitError(
            f"캐릭터 {prefix}에 팩 포즈 {getattr(pose, 'code', '?')}가 요구하는 의상 칸 {slot!r}이 없습니다. "
            f"캐릭터 JSON의 outfits에 {slot!r}을 추가하세요."
        )


def pack_outfit_negative(char: Any, pose: Any, slot: str) -> str:
    """팩 포즈의 커스텀 칸 전용 의상 네거티브(캐릭터·프로필 outfit_negatives[칸])."""
    if not is_pack_pose(pose) or not is_custom_outfit_slot(slot):
        return ""
    table = getattr(char, "outfit_negatives", None)
    return str(table.get(slot, "") or "").strip() if isinstance(table, dict) else ""


PACK_SUBFOLDERS = {"daily": "01_normal", "romance": "02_h_scenes", "adult": "02_h_scenes"}


def pack_subfolder(pose: Any) -> Optional[str]:
    """팩 포즈의 저장 폴더(scene 기준). 팩 포즈가 아니면 None."""
    scene = pack_scene(pose)
    return PACK_SUBFOLDERS.get(scene) if scene else None


def pack_background_text(pose: Any) -> Optional[str]:
    """팩 포즈의 배경 문구(작품 background_overrides 반영). background=none이면 빈 문자열, 팩 포즈가 아니면 None."""
    meta = pack_meta(pose)
    if meta is None:
        return None
    return "" if meta.get("background") == "none" else str(meta.get("background_text") or "")


def pack_size(pose: Any, default_w: int, default_h: int) -> Optional[Tuple[int, int]]:
    """팩 포즈의 생성 크기. 팩 generation 크기가 있으면 그 값, 없으면 기본 크기를 orientation 방향으로 맞춘다."""
    orient = pack_orientation(pose)
    if orient is None:
        return None
    sizes = (pack_meta(pose) or {}).get("sizes") or {}
    if orient in sizes:
        w, h = sizes[orient]
        return int(w), int(h)
    short_side, long_side = min(default_w, default_h), max(default_w, default_h)
    return (short_side, long_side) if orient == "portrait" else (long_side, short_side)


def pack_censor_required(pose: Any, is_nude: bool = False) -> Optional[bool]:
    """팩 포즈의 검열 의무. none=면제, required=대상, auto=누드 칸(또는 호출자가 누드라고 알린 경우)일 때만 대상."""
    censor = pack_censor(pose)
    if censor is None:
        return None
    if censor == "none":
        return False
    if censor == "required":
        return True
    return bool(is_nude or pack_is_nude(pose))
