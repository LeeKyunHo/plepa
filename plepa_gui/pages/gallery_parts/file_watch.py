"""
plepa_gui.pages.gallery_parts.file_watch
현재 갤러리 뷰에 표시된 에셋 파일의 외부 수정(덮어쓰기)을 경량 stat 폴링으로 감지해 썸네일·라이트박스를 자동 갱신합니다.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple


def _read_file_sig(file_path: Path) -> Tuple[int, int] | None:
    try:
        st = file_path.stat()
    except OSError:
        return None
    if st.st_size <= 0:
        return None
    return (st.st_mtime_ns, st.st_size)


def mark_path_seen(seen_sigs: Dict[Path, Tuple[int, int]], file_path: Path) -> None:
    """GUI 내부 저장·복원 직후 해당 경로의 최신 stat 시그니처를 기준값으로 등록합니다."""
    sig = _read_file_sig(file_path)
    if sig is not None:
        seen_sigs[file_path] = sig


def sync_visible_file_changes(
    active_view: Dict[str, Any],
    seen_sigs: Dict[Path, Tuple[int, int]],
    projects_dir: Path,
    refresh_single_thumbnail: Callable[[str, int], None],
    active_lightbox_cb: Dict[str, Any],
) -> List[str]:
    """현재 화면에 표시 중인 파일의 mtime/크기 변화를 감지해 썸네일과 열린 라이트박스를 즉시 갱신합니다."""
    items = active_view.get("items") or []
    changed_rels: List[str] = []
    for raw_p in items:
        p = raw_p if isinstance(raw_p, Path) else Path(raw_p)
        sig = _read_file_sig(p)
        if sig is None:
            continue
        prev = seen_sigs.get(p)
        if prev is None:
            seen_sigs[p] = sig
            continue
        if prev == sig:
            continue
        seen_sigs[p] = sig
        try:
            rel_path = p.relative_to(projects_dir).as_posix()
        except ValueError:
            continue
        ts_val = max(int(sig[0] // 1_000_000), int(time.time() * 1000))
        refresh_single_thumbnail(rel_path, ts_val)
        cb = active_lightbox_cb.get("fn")
        if callable(cb):
            cb({"rel_path": rel_path, "timestamp": ts_val, "skip_thumb": True})
        changed_rels.append(rel_path)
    return changed_rels
