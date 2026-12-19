"""
plepa_gui.pages.gallery_parts.html_grid
단일 `ui.html()` 기반 경량 매트릭스 테이블 & 그리드 HTML 렌더러 (`loading="lazy"`, `content-visibility: auto`, 부모 이벤트 위임).
"""

from __future__ import annotations

from datetime import datetime
import html
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Set, Tuple

from plepa_engine.config import PROJECTS_DIR
from plepa_gui.pages.gallery_parts.data_helpers import build_thumb_web_url

GRID_DELEGATION_JS = (
    "(e) => {"
    " const pin = e.target && e.target.closest ? e.target.closest('[data-pin-code]') : null;"
    " if (pin) { e.stopPropagation(); emit({kind: 'pin', code: pin.getAttribute('data-pin-code')}); return; }"
    " const cell = e.target && e.target.closest ? e.target.closest('[data-cell-idx]') : null;"
    " if (cell) { emit({kind: 'cell', idx: parseInt(cell.getAttribute('data-cell-idx'), 10)}); }"
    "}"
)


def _esc(val: Any) -> str:
    return html.escape(str(val or ""), quote=True)


def build_matrix_html(
    rows: List[Dict[str, Any]],
    codes: List[str],
    all_poses: Dict[str, Any],
    char_names: Dict[str, str],
    code_mtime_map: Dict[str, float],
    sort_mode: str,
    pinned_codes: List[str],
    retouched_versions: Dict[str, int],
    thumb_size: str = "md",
    blocked_codes: Optional[Dict[str, Set[str]]] = None,
) -> Tuple[str, List[Path], Dict[Path, Tuple[int, int]]]:
    """단일 HTML 테이블 문자열과 클릭 인덱스용 경로 목록·좌표 맵을 생성합니다."""
    size_key = thumb_size if thumb_size in ("sm", "md", "lg") else "md"
    col_w = {"sm": 148, "md": 228, "lg": 288}[size_key]
    pinned_set = set(pinned_codes or [])
    now_ts = time.time()
    all_visible_paths: List[Path] = []
    path_coords: Dict[Path, Tuple[int, int]] = {}

    th_cells: List[str] = [
        f'<th class="px-2.5 py-2 text-xs font-extrabold text-indigo-800 border-r border-slate-200" '
        f'style="min-width:176px;max-width:200px;position:sticky;left:0;z-index:2;background:#f1f5f9;">캐릭터 · 의상 ({len(rows)}행)</th>'
    ]
    for code in codes:
        pose_obj = all_poses.get(code)
        label_str = _esc(pose_obj.label if pose_obj else code)
        c_mtime = code_mtime_map.get(code, 0.0)
        is_pinned = code in pinned_set
        pin_cls = "plepa-pin-btn pinned" if is_pinned else "plepa-pin-btn"
        pin_txt = "📌 고정" if is_pinned else "📌"
        mtime_html = ""
        if sort_mode == "mtime_desc" and c_mtime > 0:
            m_lbl = datetime.fromtimestamp(c_mtime).strftime("%m-%d %H:%M")
            m_color = "#4f46e5;font-weight:700" if (now_ts - c_mtime) < 3600 else "#64748b"
            mtime_html = f'<div style="font-size:10px;font-family:monospace;color:{m_color};">{m_lbl}</div>'
        th_cells.append(
            f'<th class="px-1.5 py-1.5 text-center border-r border-slate-200" style="min-width:{col_w}px;width:{col_w}px;">'
            f'<div style="font-size:10px;color:#64748b;font-family:monospace;">#{_esc(code)}</div>'
            f'<div style="font-size:11px;font-weight:700;color:#0f172a;line-height:1.2;">{label_str}</div>'
            f'{mtime_html}'
            f'<button type="button" class="{pin_cls}" data-pin-code="{_esc(code)}" title="포즈 열 핀 고정/해제">{pin_txt}</button>'
            f'</th>'
        )

    body_rows: List[str] = []
    prev_prefix: Optional[str] = None
    for r_idx, row in enumerate(rows):
        prefix = row["prefix"]
        vkey = row.get("variant_key") or ""
        vdesc = row.get("variant_desc") or ""
        border_top = "border-top:2px solid #cbd5e1;" if (prev_prefix is not None and prev_prefix != prefix) else ""
        prev_prefix = prefix

        char_lbl = _esc(char_names.get(prefix, prefix))
        vkey_badge = (
            f'<span style="background:#4338ca;color:#fff;font-size:10px;font-family:monospace;padding:1px 5px;border-radius:4px;">{_esc(vkey)}</span>'
            if vkey else ""
        )
        vdesc_html = (
            f'<div style="font-size:11px;font-weight:600;color:#4338ca;margin-top:3px;line-height:1.2;">{_esc(vdesc)}</div>'
            if vdesc else ""
        )
        td_cells: List[str] = [
            f'<td class="px-2.5 py-1.5 border-r border-slate-200 align-middle" '
            f'style="background:#f8fafc;position:sticky;left:0;z-index:1;box-shadow:2px 0 4px rgba(15,23,42,0.04);">'
            f'<div style="font-size:11px;font-weight:800;color:#0f172a;line-height:1.25;">{char_lbl}</div>'
            f'<div style="display:flex;gap:4px;flex-wrap:wrap;margin-top:3px;">'
            f'<span style="background:#334155;color:#fff;font-size:10px;font-family:monospace;padding:1px 5px;border-radius:4px;">{_esc(prefix)}</span>{vkey_badge}'
            f'</div>{vdesc_html}</td>'
        ]

        for c_idx, code in enumerate(codes):
            img_path: Optional[Path] = row["cells"].get(code)
            if img_path and img_path.exists():
                rel_path = img_path.relative_to(PROJECTS_DIR).as_posix()
                thumb_url = build_thumb_web_url(rel_path, retouched_versions, file_path=img_path)
                flat_idx = len(all_visible_paths)
                all_visible_paths.append(img_path)
                path_coords[img_path] = (r_idx, c_idx)
                td_cells.append(
                    f'<td class="p-1 text-center align-middle border-r border-slate-200">'
                    f'<img class="plepa-thumb-img" src="{_esc(thumb_url)}" alt="{_esc(img_path.name)}" '
                    f'data-cell-idx="{flat_idx}" data-rel="{_esc(rel_path)}" loading="lazy" decoding="async" />'
                    f'</td>'
                )
            else:
                is_blocked = code in (blocked_codes or {}).get(prefix, ())
                empty_html = (
                    '<div class="plepa-empty-cell" style="opacity:.45;border-style:dotted;" title="이 캐릭터에게는 쓰지 않는 포즈입니다">대상 아님</div>'
                    if is_blocked else '<div class="plepa-empty-cell">미생성</div>'
                )
                td_cells.append(f'<td class="p-1 text-center align-middle border-r border-slate-200">{empty_html}</td>')
        body_rows.append(f'<tr class="border-b border-slate-200 hover:bg-indigo-50/40" style="{border_top}">{"".join(td_cells)}</tr>')

    table_html = (
        '<div style="width:100%;overflow-x:auto;">'
        f'<table class="border-collapse text-left plepa-matrix-table thumb-{size_key} bg-white">'
        f'<thead><tr class="border-b-2 border-slate-300 bg-slate-100">{"".join(th_cells)}</tr></thead>'
        f'<tbody>{"".join(body_rows)}</tbody>'
        '</table></div>'
    )
    return table_html, all_visible_paths, path_coords


def build_single_grid_html(
    assets: List[Dict[str, Any]],
    all_poses: Dict[str, Any],
    prof_map: Dict[str, Any],
    retouched_versions: Dict[str, int],
    start_idx: int = 0,
) -> Tuple[str, List[Path]]:
    """단일 캐릭터 카드 뷰용 경량 HTML 그리드를 생성합니다."""
    now_ts = time.time()
    cards: List[str] = []
    paths: List[Path] = []

    for local_i, a in enumerate(assets):
        img_path: Path = a["path"]
        paths.append(img_path)
        rel_path = img_path.relative_to(PROJECTS_DIR).as_posix()
        item_mtime = a.get("mtime")
        thumb_url = build_thumb_web_url(rel_path, retouched_versions, file_path=img_path, mtime=item_mtime)
        code = a["code"]
        pose_obj = all_poses.get(code)
        label_str = _esc(pose_obj.label if pose_obj else a.get("label", code))
        vkey = str(a.get("variant") or "")
        vdesc = str(prof_map.get(vkey, {}).get("description") or "") if vkey else ""
        mtime_val = item_mtime or 0.0
        mtime_str = datetime.fromtimestamp(mtime_val).strftime("%m-%d %H:%M") if mtime_val else ""
        badge_html = ""
        if (now_ts - mtime_val) < 3600:
            badge_html = '<span style="background:#4f46e5;color:#fff;font-size:10px;font-weight:700;padding:1px 6px;border-radius:4px;">NEW</span>'
        elif a.get("censored_path"):
            badge_html = '<span style="background:#0284c7;color:#fff;font-size:10px;padding:1px 6px;border-radius:4px;">검열본</span>'
        v_html = f'<div style="font-size:11px;font-weight:600;color:#4f46e5;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">[{_esc(vkey)}] {_esc(vdesc)}</div>' if vkey else ""
        flat_idx = start_idx + local_i
        cards.append(
            f'<div class="plepa-grid-card">'
            f'<img class="plepa-grid-thumb" src="{_esc(thumb_url)}" alt="{_esc(img_path.name)}" '
            f'data-cell-idx="{flat_idx}" data-rel="{_esc(rel_path)}" loading="lazy" decoding="async" />'
            f'<div style="display:flex;justify-content:space-between;align-items:center;margin-top:8px;padding:0 2px;gap:6px;">'
            f'<div style="min-width:0;flex:1;">'
            f'<div style="font-size:12px;font-weight:700;color:#0f172a;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">#{_esc(code)} {label_str}</div>'
            f'{v_html}'
            f'<div style="font-size:10px;color:#64748b;font-family:monospace;">{(a["size_bytes"]/1024):.0f} KB · {mtime_str}</div>'
            f'</div>{badge_html}</div></div>'
        )
    grid_html = f'<div class="plepa-grid-cards">{"".join(cards)}</div>'
    return grid_html, paths


def build_misc_grid_html(
    assets: List[Dict[str, Any]],
    retouched_versions: Dict[str, int],
) -> Tuple[str, List[Path]]:
    """비포즈/참고 시트/배경용 경량 HTML 그리드를 생성합니다."""
    cards: List[str] = []
    paths: List[Path] = []
    for idx, a in enumerate(assets):
        img_path: Path = a["path"]
        paths.append(img_path)
        rel_path = img_path.relative_to(PROJECTS_DIR).as_posix()
        thumb_url = build_thumb_web_url(rel_path, retouched_versions, file_path=img_path)
        type_str = a.get("type", "misc")
        bg_col = {"reference": "#6d28d9", "background": "#1d4ed8", "npc": "#be185d", "monster": "#b91c1c"}.get(type_str, "#047857")
        cards.append(
            f'<div class="plepa-grid-card">'
            f'<img class="plepa-grid-thumb" src="{_esc(thumb_url)}" alt="{_esc(a["name"])}" '
            f'data-cell-idx="{idx}" data-rel="{_esc(rel_path)}" loading="lazy" decoding="async" />'
            f'<div style="margin-top:8px;padding:0 2px;">'
            f'<div style="display:flex;justify-content:space-between;align-items:center;">'
            f'<span style="background:{bg_col};color:#fff;font-size:10px;padding:1px 6px;border-radius:4px;">{_esc(a["category"])}</span>'
            f'<span style="font-size:10px;color:#64748b;font-family:monospace;">{(a["size_bytes"]/1024):.0f} KB</span>'
            f'</div>'
            f'<div style="font-size:12px;font-weight:700;color:#0f172a;margin-top:4px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;">{_esc(a["name"])}</div>'
            f'<div style="font-size:10px;color:#64748b;font-family:monospace;">📁 {_esc(a.get("folder", ""))}</div>'
            f'</div></div>'
        )
    grid_html = f'<div class="plepa-grid-cards">{"".join(cards)}</div>'
    return grid_html, paths
