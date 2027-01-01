"""
plepa_gui.pages.gallery_parts.cache
갤러리 로스터별 파일 시스템 스캔(`variant_groups`, `char_counts`, `pose_scope`) 통합 메모리 캐시.
"""

from __future__ import annotations

import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from plepa_engine.anima_pairs import pair_meta, resolve_cast
from plepa_engine.config import PROJECTS_DIR
from plepa_engine.services.asset_service import default_asset_service
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.pose_pack_selection import is_pack_db
from plepa_engine.services.pose_service import default_pose_service, pose_display_sort_key

_CACHE_LOCK = threading.RLock()
_SNAPSHOT_CACHE: Dict[Tuple[str, str], Dict[str, Any]] = {}


def _build_roster_snapshot(roster: str) -> Dict[str, Any]:
    """로스터 내 캐릭터 메타·프로필·에셋 그룹·포즈 범위를 1회 스캔으로 통합 수집합니다."""
    chars = default_character_service.list_characters(roster=roster)
    char_counts: Dict[str, int] = {}
    char_names: Dict[str, str] = {}
    char_profiles_map: Dict[str, Dict[str, Any]] = {}
    variant_groups_by_char: Dict[str, List[Tuple[str, List[Dict[str, Any]]]]] = {}
    existing_codes_set: set[str] = set()
    char_genders: set[str] = set()

    for _, c, _ in chars:
        pfx = c.prefix
        char_names[pfx] = c.name or pfx
        profs = getattr(c, "profiles", None) or {}
        if profs:
            char_profiles_map[pfx] = profs
        groups = default_asset_service.list_character_variant_groups(
            pfx, roster, profile_order=list(profs.keys())
        )
        variant_groups_by_char[pfx] = groups
        char_counts[pfx] = sum(len(items) for _, items in groups)
        char_genders.add((getattr(c, "gender", "") or "female").strip().lower())
        for _, items in groups:
            for item in items:
                code = str(item.get("code") or "").strip()
                if code and not item.get("stale"):
                    existing_codes_set.add(code)

    # 미생성 목록은 작품 포즈(번호 또는 팩)와 확정 2~3인 포즈로만 잡고, 이름과 검색에는 애니마 포즈까지 쓴다
    roster_poses = default_pose_service.load_pose_db(engine="sdxl", roster=roster)
    pairs = default_asset_service.confirmed_pairs(roster, [existing_codes_set])
    is_pack = is_pack_db(roster_poses)
    all_poses = {
        code: pose for code, pose in default_pose_service.load_label_db(roster).items()
        if not is_pack or code in roster_poses or code in existing_codes_set or pair_meta(pose)
    }
    # 캐릭터별 "대상 아님" 코드(성별·전용 포즈 범위 밖): 매트릭스에서 미생성과 구분해 보여 준다
    blocked_codes_by_char = {
        c.prefix: {
            code for code, pose in all_poses.items()
            if not default_pose_service.is_pose_allowed_for_character(pose, c, roster=roster, code=code)
            or (code in pairs and not resolve_cast(c, [], pose)[0])
        }
        for _, c, _ in chars
    }
    existing_codes = sorted(
        existing_codes_set,
        key=lambda code: pose_display_sort_key(code, all_poses.get(code)),
    )
    # 포즈 팩 작품은 코어 포즈 세트(번호 목록)가 맞지 않으므로 세트 대신 그룹 칩을 쓴다
    pose_sets = [] if is_pack else default_pose_service.load_pose_sets()
    has_otokonoko = "otokonoko" in char_genders
    otokonoko_only = char_genders == {"otokonoko"}
    roster_l = (roster or "").strip().lower()

    set_options: Dict[str, str] = {"all": f"전체 보유 포즈 ({len(existing_codes)}종)"}
    matched_codes_by_set: Dict[str, List[str]] = {"all": list(existing_codes)}
    for s in pose_sets:
        sid = (s.id or "").lower()
        if not has_otokonoko and (sid.startswith("oto_") or "otokonoko" in sid or sid == "unified_152"):
            continue
        if otokonoko_only and sid in ("h_scenes_52", "unified_100", "campus_108", "unified_152"):
            continue
        if sid.startswith("wuxia_") and roster_l not in ("murim", "wuxia"):
            continue
        if sid.startswith("spy_") and roster_l != "spy":
            continue
        matched = sorted(
            [code for code in s.codes if code in existing_codes_set],
            key=lambda code: pose_display_sort_key(code, all_poses.get(code)),
        )
        if not matched:
            continue
        set_options[s.id] = f"{s.name} ({len(matched)}종)"
        matched_codes_by_set[s.id] = matched

    return {
        "roster": roster,
        "built_at": time.time(),
        "char_counts": char_counts,
        "char_names": char_names,
        "char_profiles_map": char_profiles_map,
        "variant_groups_by_char": variant_groups_by_char,
        "existing_codes": existing_codes,
        "existing_codes_set": existing_codes_set,
        "all_poses": all_poses,
        "expected_codes": [*roster_poses, *pairs],
        "blocked_codes_by_char": blocked_codes_by_char,
        "set_options": set_options,
        "matched_codes_by_set": matched_codes_by_set,
        "total_assets": sum(char_counts.values()),
    }


def get_cached_roster_snapshot(roster: str, force_refresh: bool = False) -> Dict[str, Any]:
    """로스터 단위 스캔 캐시를 조회하며, 없으면 1회 스캔하여 저장합니다."""
    key = (str(PROJECTS_DIR), roster)
    with _CACHE_LOCK:
        if not force_refresh and key in _SNAPSHOT_CACHE:
            return _SNAPSHOT_CACHE[key]
    snap = _build_roster_snapshot(roster)
    with _CACHE_LOCK:
        _SNAPSHOT_CACHE[key] = snap
    return snap


def invalidate_roster_cache(roster: Optional[str] = None) -> None:
    """생성·삭제·복원·새로고침 시 로스터 스캔 캐시를 무효화합니다."""
    with _CACHE_LOCK:
        if not roster:
            _SNAPSHOT_CACHE.clear()
            return
        to_del = [k for k in _SNAPSHOT_CACHE if k[1] == roster]
        for k in to_del:
            _SNAPSHOT_CACHE.pop(k, None)
