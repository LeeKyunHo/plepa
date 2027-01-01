"""
plepa_engine.censor.pack_policy
작품별 포즈 팩 작품의 검열 판정 보조.

팩 작품(projects/<작품>/pose_pack.json이 있는 작품)의 포즈는 번호 대역·폴더 이름 대신
포즈 팩의 명시 필드(censor·scene)로 검열 의무와 체위 분류 대상 여부를 정한다.
팩 작품이 아니면 모든 함수가 None/False를 돌려줘 기존 판정 경로를 그대로 탄다.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Any, Optional, Tuple, Union

from plepa_engine.pipeline.pack_rules import is_pack_pose, pack_censor_required

from ._runtime import facade_get
from .constants import _get_cached_pose_db

logger = logging.getLogger(__name__)


def roster_has_pack(roster: Optional[str]) -> bool:
    """팩 작품 여부. services 패키지 순환 import를 피하려고 지연 import한다."""
    from plepa_engine.services.pose_packs import roster_has_pack as _has_pack

    return _has_pack(roster)


_FILE_CODE_RE = re.compile(r"_(\d{3})(?:_|\.)")


def _normalize_pack_code(pose_code: Union[str, int, None], file_path: Union[str, Path, None]) -> Optional[str]:
    if pose_code is not None:
        raw = str(pose_code).strip()
        return raw.zfill(3) if raw.isdigit() else raw
    if file_path is not None:
        m = _FILE_CODE_RE.search(Path(file_path).name)
        if m:
            return m.group(1)
    return None


def lookup_pack_pose(
    pose_code: Union[str, int, None], roster: Optional[str], file_path: Union[str, Path, None] = None
) -> Tuple[bool, Optional[Any]]:
    """(팩 작품 여부, 팩 포즈 또는 None). 팩 작품이 아니면 (False, None)."""
    if not roster_has_pack(roster):
        return False, None
    code = _normalize_pack_code(pose_code, file_path)
    entry = facade_get("_get_cached_pose_db", _get_cached_pose_db)(roster=roster).get(code) if code else None
    return True, (entry if is_pack_pose(entry) else None)


def pack_censor_decision(
    pose: Any,
    pose_code: Union[str, int, None],
    file_path: Union[str, Path, None],
    roster: Optional[str],
    is_nude: bool,
) -> Optional[bool]:
    """팩 포즈면 명시 censor로 결정한다. 팩 작품인데 포즈를 찾지 못하면 안전하게 검열 대상으로 본다."""
    if pose is not None:
        return pack_censor_required(pose, is_nude) if is_pack_pose(pose) else None
    is_pack, entry = lookup_pack_pose(pose_code, roster, file_path)
    if not is_pack:
        return None
    if entry is None:
        logger.warning("[Censor] 팩 작품 %s에서 포즈를 찾지 못해 검열 대상으로 처리합니다 (code=%s, file=%s)", roster, pose_code, file_path)
        return True
    return pack_censor_required(entry, is_nude)


def infer_pack_roster(file_path: Union[str, Path]) -> Optional[str]:
    """파일이 속한 작품 폴더(PROJECTS_DIR/<작품>/ 또는 경로의 projects/<작품>/)를 찾아, 팩 작품일 때만 돌려준다."""
    from plepa_engine import config

    path = Path(file_path)
    roster: Optional[str] = None
    try:
        roster = path.resolve().relative_to(Path(config.PROJECTS_DIR).resolve()).parts[0]
    except (ValueError, IndexError, OSError):
        parts = [p.lower() for p in path.parts]
        if "projects" in parts and parts.index("projects") + 1 < len(parts):
            roster = path.parts[parts.index("projects") + 1]
    return roster if roster and roster_has_pack(roster) else None
