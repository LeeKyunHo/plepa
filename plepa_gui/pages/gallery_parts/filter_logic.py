"""
plepa_gui.pages.gallery_parts.filter_logic
갤러리 하이브리드 포즈 필터(섹션 칩·검색·다중 선택·상태 토글·핀), 페이지네이션 및 localStorage 상태 직렬화.
"""

from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

from plepa_gui.pages.gallery_parts.data_helpers import pose_sort_key
from plepa_gui.pages.gallery_parts.pack_filters import (
    ANIMA_CHIPS,
    CENSOR_TARGET_KEY,
    CENSOR_TARGET_LABEL,
    anima_bucket,
    is_pose_censor_target,
    pack_bucket,
    pack_section_chips,
    pack_section_keys,
)

SECTION_LABELS: List[Tuple[str, str]] = [
    ("all", "전체"),
    ("emotions", "감정 (000~019)"),
    ("daily", "일상 (020~050)"),
    ("events", "이벤트 (051~059)"),
    ("romance", "로맨스 (060~079)"),
    ("adult", "성인 (080~209)"),
    ("extra", "테마/장르"),
    *ANIMA_CHIPS,
]

_CODE_LIST_RE = re.compile(r"^[0-9a-zA-Z,\s]+$")


def resolve_pose_section_bucket(code: str, pose_entry: Optional[Any] = None) -> str:
    """포즈 코드 또는 섹션 메타로부터 UI 필터용 섹션 키를 반환합니다. 팩 포즈는 `group:<이름>`."""
    pack_key = pack_bucket(pose_entry)
    if pack_key is not None:
        return pack_key
    anima_key = anima_bucket(pose_entry)
    if anima_key is not None:
        return anima_key
    sec = (getattr(pose_entry, "section", "") or "").strip().lower()
    if sec in ("emotions", "daily_events", "romance"):
        return "events" if sec == "daily_events" else sec
    if sec in ("poses", "daily"):
        return "daily"
    if sec in ("h_scenes", "special_h", "special_female_h", "scenes_otokonoko", "special_otokonoko", "special_otokonoko_h"):
        return "adult"
    if sec in ("spy_actions", "wuxia_actions", "swimsuit", "bunny", "maid", "bdsm", "combat"):
        return "extra"

    c = (code or "").strip()
    if c.isdigit():
        num = int(c)
        if num <= 19:
            return "emotions"
        if num <= 50:
            return "daily"
        if num <= 59:
            return "events"
        if num <= 79:
            return "romance"
        if num <= 209:
            return "adult"
    return "extra"


def parse_pose_search_tokens(query: str) -> Tuple[Optional[List[str]], str]:
    """검색어가 쉼표/공백 구분 코드 목록(`020,088`)이면 정규화 코드 리스트를 반환합니다."""
    q = (query or "").strip()
    if not q:
        return None, ""
    if ("," in q or q.isdigit()) and _CODE_LIST_RE.match(q):
        raw_parts = [part.strip() for part in re.split(r"[,\s]+", q) if part.strip()]
        tokens: List[str] = []
        for tok in raw_parts:
            tokens.append(tok.zfill(3) if tok.isdigit() and len(tok) <= 3 else tok.lower())
        if tokens:
            return tokens, ""
    return None, q.lower()


def matches_pose_search(code: str, pose_entry: Optional[Any], query: str) -> bool:
    """포즈 코드·라벨·설명이 검색어 또는 쉼표 코드 목록에 일치하는지 판정합니다."""
    code_tokens, text_q = parse_pose_search_tokens(query)
    c_low = (code or "").strip().lower()
    if code_tokens is not None:
        return any(c_low == tok or tok in c_low for tok in code_tokens)
    if not text_q:
        return True
    label = (getattr(pose_entry, "label", "") or "").lower()
    desc = (getattr(pose_entry, "description", "") or "").lower()
    sec = (getattr(pose_entry, "section", "") or "").lower()
    return text_q in c_low or text_q in label or text_q in desc or text_q in sec


def get_available_section_chips(codes: List[str], all_poses: Dict[str, Any]) -> List[Tuple[str, str, int]]:
    """보유·전체 포즈 기준 활성 섹션 칩 목록 `(key, label, count)`를 반환합니다. 팩 작품은 그룹 칩."""
    pack_chips = pack_section_chips(codes, all_poses)
    if pack_chips is not None:
        return pack_chips
    counts: Dict[str, int] = {k: 0 for k, _ in SECTION_LABELS}
    counts["all"] = len(codes)
    for code in codes:
        bucket = resolve_pose_section_bucket(code, all_poses.get(code))
        counts[bucket] = counts.get(bucket, 0) + 1
    out: List[Tuple[str, str, int]] = []
    censor_cnt = sum(1 for code in codes if is_pose_censor_target(code, all_poses.get(code)))
    for key, label in SECTION_LABELS:
        if key == "all" or counts.get(key, 0) > 0:
            out.append((key, label, counts.get(key, 0)))
        if key == "all" and censor_cnt > 0:
            out.append((CENSOR_TARGET_KEY, CENSOR_TARGET_LABEL, censor_cnt))
    return out


def filter_matrix_pose_codes(
    state: Dict[str, Any],
    roster_scope: Dict[str, Any],
    all_poses: Dict[str, Any],
) -> List[str]:
    """섹션·검색·프리셋·다중피커·핀·상태 토글 조건에 맞는 포즈 코드 목록을 산출합니다."""
    status_filter = state.get("status_filter", "generated")
    existing_codes: List[str] = list(roster_scope.get("existing_codes") or [])
    existing_set = set(existing_codes)

    pose_set_id = state.get("pose_set", "all")
    if status_filter in ("all", "missing"):
        pool = roster_scope.get("expected_codes") if status_filter == "missing" else None
        all_db_codes = sorted(pool or all_poses, key=lambda c: pose_sort_key(c, all_poses))
        if pose_set_id != "all" and pose_set_id in roster_scope.get("matched_codes_by_set", {}):
            base_codes = list(roster_scope["matched_codes_by_set"][pose_set_id])
        else:
            base_codes = all_db_codes if (status_filter == "missing" or state.get("search_query") or state.get("pose_section", "all") != "all" or state.get("picked_codes")) else existing_codes
    else:
        if pose_set_id != "all" and pose_set_id in roster_scope.get("matched_codes_by_set", {}):
            base_codes = list(roster_scope["matched_codes_by_set"][pose_set_id])
        else:
            base_codes = existing_codes

    section = state.get("pose_section", "all")
    if section == CENSOR_TARGET_KEY:
        base_codes = [c for c in base_codes if is_pose_censor_target(c, all_poses.get(c))]
    elif section and section != "all":
        base_codes = [c for c in base_codes if resolve_pose_section_bucket(c, all_poses.get(c)) == section]

    query = (state.get("search_query") or "").strip()
    if query:
        base_codes = [c for c in base_codes if matches_pose_search(c, all_poses.get(c), query)]

    picked = state.get("picked_codes") or []
    if picked:
        picked_set = set(picked)
        base_codes = [c for c in base_codes if c in picked_set]

    if state.get("pin_only"):
        pinned_set = set(state.get("pinned_codes") or [])
        base_codes = [c for c in base_codes if c in pinned_set]

    if status_filter == "generated":
        base_codes = [c for c in base_codes if c in existing_set]
    return base_codes


def resolve_visible_matrix_codes(
    codes: List[str],
    rows: List[Dict[str, Any]],
    state: Dict[str, Any],
    blocked_codes: Optional[Dict[str, Any]] = None,
) -> List[str]:
    """선택된 행과 상태 토글(`all`/`generated`/`missing`/`recent`) 기준으로 실제 표시할 포즈 코드를 필터링합니다."""
    status_filter = state.get("status_filter", "generated")
    if status_filter == "missing":
        blocked = blocked_codes or {}
        return [
            c for c in codes
            if any(
                c not in blocked.get(r["prefix"], ()) and not (r["cells"].get(c) and r["cells"][c].exists())
                for r in rows
            )
        ]
    has_explicit_filter = bool(
        state.get("search_query")
        or state.get("pose_section", "all") != "all"
        or state.get("picked_codes")
    )
    if status_filter in ("generated", "recent") or (status_filter == "all" and not has_explicit_filter):
        return [c for c in codes if any(r["cells"].get(c) and r["cells"][c].exists() for r in rows)]
    return codes


def paginate_items(items: List[Any], page: int, page_size: int) -> Tuple[List[Any], int, int]:
    """목록을 안전한 페이지 범위로 슬라이스하고 `(page_items, clamped_page, total_pages)`를 반환합니다."""
    size = max(1, int(page_size))
    total_pages = max(1, (len(items) + size - 1) // size)
    safe_page = min(max(1, int(page or 1)), total_pages)
    start = (safe_page - 1) * size
    return items[start : start + size], safe_page, total_pages


def extract_persisted_filter_state(state: Dict[str, Any]) -> Dict[str, Any]:
    """로스터별 `localStorage`에 저장할 경량 필터 상태를 직렬화합니다."""
    return {
        "view_mode": state.get("view_mode", "matrix"),
        "selected_chars": list(state.get("selected_chars") or []),
        "single_char": state.get("single_char", ""),
        "pose_set": state.get("pose_set", "all"),
        "pose_section": state.get("pose_section", "all"),
        "search_query": state.get("search_query", ""),
        "picked_codes": list(state.get("picked_codes") or []),
        "pinned_codes": list(state.get("pinned_codes") or []),
        "pin_only": bool(state.get("pin_only", False)),
        "status_filter": state.get("status_filter", "generated"),
        "matrix_sort": state.get("matrix_sort", "code_asc"),
        "single_sort": state.get("single_sort", "mtime_desc"),
        "page_size": int(state.get("page_size", 12)),
        "matrix_page": int(state.get("matrix_page", 1)),
        "single_page": int(state.get("single_page", 1)),
        "thumb_size": state.get("thumb_size", "md"),
        "reroll_auto_qc": bool(state.get("reroll_auto_qc", False)),
        "custom_presets": dict(state.get("custom_presets") or {}),
    }


def apply_persisted_filter_state(state: Dict[str, Any], saved: Any, roster_scope: Dict[str, Any]) -> bool:
    """`localStorage`에서 복원한 필터 상태를 안전하게 검증 후 적용합니다."""
    if not isinstance(saved, dict) or not saved:
        return False
    valid_chars = set((roster_scope.get("char_counts") or {}).keys())
    if "selected_chars" in saved and isinstance(saved["selected_chars"], list):
        filtered_chars = [str(c) for c in saved["selected_chars"] if str(c) in valid_chars]
        if filtered_chars or not valid_chars:
            state["selected_chars"] = filtered_chars
    if saved.get("view_mode") in ("matrix", "single", "censor", "misc"):
        state["view_mode"] = saved["view_mode"]
    if saved.get("single_char") in valid_chars:
        state["single_char"] = saved["single_char"]
    if saved.get("pose_set") in (roster_scope.get("set_options") or {}):
        state["pose_set"] = saved["pose_set"]
    valid_sections = {k for k, _ in SECTION_LABELS} | {CENSOR_TARGET_KEY} | pack_section_keys(roster_scope.get("all_poses") or {})
    if saved.get("pose_section") in valid_sections:
        state["pose_section"] = saved["pose_section"]
    if isinstance(saved.get("search_query"), str):
        state["search_query"] = saved["search_query"]
    for list_key in ("picked_codes", "pinned_codes"):
        if isinstance(saved.get(list_key), list):
            state[list_key] = [str(x) for x in saved[list_key] if str(x)]
    if isinstance(saved.get("pin_only"), bool):
        state["pin_only"] = bool(saved["pin_only"]) and bool(state.get("pinned_codes"))
    if saved.get("status_filter") in ("all", "generated", "missing", "recent"):
        state["status_filter"] = saved["status_filter"]
    if saved.get("matrix_sort") in ("code_asc", "mtime_desc"):
        state["matrix_sort"] = saved["matrix_sort"]
    if saved.get("single_sort") in ("code_asc", "mtime_desc"):
        state["single_sort"] = saved["single_sort"]
    if isinstance(saved.get("page_size"), int) and saved["page_size"] in (4, 6, 9, 12, 16, 24):
        state["page_size"] = saved["page_size"]
    if saved.get("thumb_size") in ("sm", "md", "lg"):
        state["thumb_size"] = saved["thumb_size"]
    if isinstance(saved.get("reroll_auto_qc"), bool):
        state["reroll_auto_qc"] = saved["reroll_auto_qc"]
    for page_key in ("matrix_page", "single_page"):
        if isinstance(saved.get(page_key), int) and saved[page_key] >= 1:
            state[page_key] = saved[page_key]
    if isinstance(saved.get("custom_presets"), dict):
        state["custom_presets"] = {
            str(k): [str(x) for x in v]
            for k, v in saved["custom_presets"].items()
            if isinstance(v, list)
        }
    return True
