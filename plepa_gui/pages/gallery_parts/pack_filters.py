"""
plepa_gui.pages.gallery_parts.pack_filters
포즈 팩 작품의 갤러리 묶음 칩.

코어 작품은 섹션 이름·번호 대역(감정 000~019 등)으로 칩을 나누지만, 팩 포즈는 번호에 뜻이 없으므로
팩의 `group` 필드로 칩을 만든다. 칩 키는 `group:<그룹 이름>`이고, 그룹이 없는 포즈는 `group:`(미분류)다.
팩 작품이 아니면 모든 함수가 None을 돌려줘 기존 칩 로직을 그대로 탄다.
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

from plepa_engine.pipeline.pack_rules import is_pack_pose, pack_meta
from plepa_engine.services.pose_pack_selection import is_pack_db, pack_groups

GROUP_KEY_PREFIX = "group:"
UNGROUPED_KEY = GROUP_KEY_PREFIX
UNGROUPED_LABEL = "미분류"
CENSOR_TARGET_KEY = "censor_target"
CENSOR_TARGET_LABEL = "🔍 검열 대상"
ANIMA_CHIPS: List[Tuple[str, str]] = [("pairs", "2~3인 (P)"), ("general", "범용 (U)"), ("world", "세계관")]
_ANIMA_SECTIONS = {
    "pair_poses": "pairs", "general_poses": "general", "world_poses": "world", "world_general_poses": "world",
}


def is_pose_censor_target(code: str, pose_entry: Optional[Any]) -> bool:
    """검열할 대상·검열된 포즈(팩 `censor: required` 또는 코어 검열 의무 포즈)인지 판정합니다."""
    if is_pack_pose(pose_entry):
        return (pack_meta(pose_entry) or {}).get("censor") == "required"
    if pose_entry is None and not code:
        return False
    try:
        from plepa_engine.censor.policy import is_pose_censor_required
        return bool(is_pose_censor_required(pose_code=code, pose=pose_entry))
    except Exception:
        return False


def anima_bucket(pose_entry: Optional[Any]) -> Optional[str]:
    """애니마 포즈(data/anima_poses)면 `pairs`/`general`/`world` 칩 키, 아니면 None."""
    return _ANIMA_SECTIONS.get(getattr(pose_entry, "section", "") or "")


def pack_bucket(pose_entry: Optional[Any]) -> Optional[str]:
    """팩 포즈면 `group:<이름>` 칩 키, 아니면 None."""
    if not is_pack_pose(pose_entry):
        return None
    return GROUP_KEY_PREFIX + ((pack_meta(pose_entry) or {}).get("group") or "")


def pack_section_chips(codes: List[str], all_poses: Dict[str, Any]) -> Optional[List[Tuple[str, str, int]]]:
    """팩 작품이면 `[(all, 전체, n), (group:이름, 이름, n), ...]`, 아니면 None. 개수가 0인 그룹도 팩 순서대로 보인다."""
    if not is_pack_db(all_poses):
        return None
    counts: Dict[str, int] = {}
    for code in codes:
        key = pack_bucket(all_poses.get(code)) or anima_bucket(all_poses.get(code))
        if key is not None:
            counts[key] = counts.get(key, 0) + 1
    out = [("all", "전체", len(codes))]
    censor_cnt = sum(1 for code in codes if is_pose_censor_target(code, all_poses.get(code)))
    if censor_cnt > 0:
        out.append((CENSOR_TARGET_KEY, CENSOR_TARGET_LABEL, censor_cnt))
    out.extend((GROUP_KEY_PREFIX + g, g, counts.get(GROUP_KEY_PREFIX + g, 0)) for g in pack_groups(all_poses))
    if counts.get(UNGROUPED_KEY):
        out.append((UNGROUPED_KEY, UNGROUPED_LABEL, counts[UNGROUPED_KEY]))
    out.extend((key, label, counts[key]) for key, label in ANIMA_CHIPS if counts.get(key))
    return out


def pack_section_keys(all_poses: Dict[str, Any]) -> Set[str]:
    """저장된 필터 복원 때 허용할 팩 칩 키. 팩 작품이 아니면 빈 집합."""
    chips = pack_section_chips(list(all_poses), all_poses) if all_poses else None
    return {key for key, _, _ in chips} if chips else set()


def pack_section_select_options(all_poses: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """포즈 다중 선택 피커의 섹션 선택지. 팩 작품이 아니면 None."""
    chips = pack_section_chips(list(all_poses), all_poses)
    if chips is None:
        return None
    return {key: ("전체 그룹" if key == "all" else label) for key, label, _ in chips}
