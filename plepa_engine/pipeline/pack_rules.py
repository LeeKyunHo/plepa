"""
plepa_engine.pipeline.pack_rules
작품별 포즈 팩 포즈의 명시 필드 조회 헬퍼.

팩 포즈는 PoseEntry.flags["pack"]에 장면·인원·배경·의상·방향·검열 값을 갖는다.
각 엔진 판정부는 이 값이 있으면 그대로 따르고, 없으면(코어 DB 포즈) 기존 추측 규칙을 탄다.
여기 함수들은 값이 없으면 None을 돌려줘 "판정 보류"를 뜻한다. 훅 연결은 설계서 2·3단계에서 한다.
"""

from __future__ import annotations

from typing import Any, Dict, Optional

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


def pack_is_nude(pose: Any) -> Optional[bool]:
    outfit = pack_outfit(pose)
    return None if outfit is None else outfit == "nude"
