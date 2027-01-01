"""
plepa_gui.pages.gallery_parts.data_helpers
갤러리 로스터/포즈/매니페스트 파싱 및 URL 빌더 유틸리티.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional
import urllib.parse

from nicegui import ui
from plepa_engine.config import PROJECTS_DIR
from plepa_engine.services.asset_scope import list_live_files
from plepa_engine.services.pose_service import pose_display_sort_key
from plepa_gui.components.header import get_active_roster, get_available_rosters
from plepa_gui.pages.gallery_parts.cache import (
    get_cached_roster_snapshot,
    invalidate_roster_cache,
)

logger = logging.getLogger(__name__)


def parse_manifest_items_map(raw_doc: Any) -> Dict[str, Dict[str, Any]]:
    """_batch_manifest.json 문서(items 리스트 또는 레거시 딕셔너리)를 포즈 코드 기준 맵으로 안전하게 정규화합니다."""
    if not isinstance(raw_doc, dict):
        return {}
    top_ts = raw_doc.get("timestamp", "-")
    raw_items = raw_doc.get("items", [])
    loaded_m: Dict[str, Dict[str, Any]] = {}
    if isinstance(raw_items, list):
        for it in raw_items:
            if isinstance(it, dict) and "code" in it:
                entry = dict(it)
                entry.setdefault("timestamp", top_ts)
                loaded_m[str(it["code"]).strip()] = entry
    elif isinstance(raw_items, dict):
        for k, v in raw_items.items():
            if isinstance(v, dict):
                entry = dict(v)
                entry.setdefault("timestamp", top_ts)
                loaded_m[str(k).strip()] = entry
    return loaded_m


def safe_notify(msg: str, type: str = "info") -> None:
    """UI 컨텍스트 유무와 무관하게 알림을 안전하게 호출합니다."""
    try:
        ui.notify(msg, type=type)
    except Exception as exc:
        logger.debug("ui.notify skipped (%s): %s", type, exc)


def detect_best_default_roster() -> str:
    """전역 활성 로스터를 기본값으로 사용하고 없을 시 활성 로스터 중 최다 에셋 로스터를 선택."""
    active_r = get_active_roster()
    if (PROJECTS_DIR / active_r).is_dir():
        return active_r
    best_roster = get_available_rosters()[0]
    max_count = 0
    for r_name in get_available_rosters():
        assets_dir = PROJECTS_DIR / r_name / "assets"
        if not assets_dir.is_dir():
            continue
        webp_count = len(list_live_files(assets_dir, "*.webp"))
        if webp_count > max_count:
            max_count = webp_count
            best_roster = r_name
    return best_roster


def pose_sort_key(code: str, all_poses: Optional[Dict[str, Any]] = None) -> tuple[int, int, str]:
    """포즈 DB `sort_order` 우선 · 숫자/영숫자 폴백 기준으로 포즈 표시 순서를 정렬합니다."""
    entry = all_poses.get(code) if isinstance(all_poses, dict) else None
    return pose_display_sort_key(code, entry)


def get_character_asset_counts(roster: str, force_refresh: bool = False) -> Dict[str, int]:
    """로스터 내 캐릭터별 생성된 에셋 개수 맵 반환 (`ckpt_*` 다중 프로필 합산, 캐시 활용)."""
    snap = get_cached_roster_snapshot(roster, force_refresh=force_refresh)
    return dict(snap["char_counts"])


def get_roster_gallery_pose_scope(roster: str, force_refresh: bool = False) -> Dict[str, Any]:
    """
    현재 로스터에서 실제 이미지가 1장 이상 생성된 포즈 코드와
    해당 로스터의 성별·보유 에셋에 부합하는 '포즈 범위' 옵션을 반환합니다.
    """
    snap = get_cached_roster_snapshot(roster, force_refresh=force_refresh)
    return {
        "char_counts": dict(snap["char_counts"]),
        "existing_codes": list(snap["existing_codes"]),
        "set_options": dict(snap["set_options"]),
        "matched_codes_by_set": {k: list(v) for k, v in snap["matched_codes_by_set"].items()},
        "total_assets": snap["total_assets"],
        "char_names": dict(snap["char_names"]),
        "char_profiles_map": dict(snap["char_profiles_map"]),
        "variant_groups_by_char": snap["variant_groups_by_char"],
        "all_poses": snap["all_poses"],
        "expected_codes": list(snap["expected_codes"]),
        "blocked_codes_by_char": snap["blocked_codes_by_char"],
    }


def build_asset_web_url(
    rel_path: str,
    retouched_versions: Dict[str, int],
    file_path: Optional[Path] = None,
    mtime: Optional[float] = None,
) -> str:
    """브라우저 캐시 무효화 타임스탬프 쿼리를 포함한 정적 원본 URL을 생성합니다."""
    ver = retouched_versions.get(rel_path)
    if ver is None:
        if mtime is not None:
            ver = int(mtime * 1000)
        elif file_path is not None:
            try:
                ver = int(file_path.stat().st_mtime * 1000)
            except OSError:
                ver = None
    return f"/projects_static/{rel_path}?t={ver}" if ver else f"/projects_static/{rel_path}"


def build_thumb_web_url(
    rel_path: str,
    retouched_versions: Dict[str, int],
    file_path: Optional[Path] = None,
    mtime: Optional[float] = None,
    width: int = 280,
) -> str:
    """매트릭스/그리드 썸네일 전용 경량 `/api/thumb` URL을 생성합니다."""
    ver = retouched_versions.get(rel_path)
    if ver is None:
        if mtime is not None:
            ver = int(mtime * 1000)
        elif file_path is not None:
            try:
                ver = int(file_path.stat().st_mtime * 1000)
            except OSError:
                ver = 0
    q_rel = urllib.parse.quote(rel_path, safe="/")
    return f"/api/thumb?rel={q_rel}&w={width}&v={ver}"
