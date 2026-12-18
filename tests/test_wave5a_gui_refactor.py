"""
tests/test_wave5a_gui_refactor.py
Wave 5-A(plepa_gui 정적 에셋 분리, 대형 페이지/라우터 모듈화, AST Allowlist 0건 달성) 회귀 테스트.
"""

from __future__ import annotations

import ast
from pathlib import Path

from plepa_engine.config import ROOT_DIR
import plepa_gui.api_routes as api_routes_mod
from plepa_gui.components import retouch_editor
from plepa_gui.pages import (
    backgrounds,
    characters,
    gallery,
    generate,
    mobile_viewer,
    pose_sets,
    poses,
    settings,
)
from tests.test_contract_guards import (
    _FUNCTION_LINE_RATCHET_CAPS,
    _MODULE_LINE_RATCHET_CAPS,
)


def test_plepa_gui_ast_caps_and_no_allowlist_entries():
    """plepa_gui/ 하위 전 파이썬 파일 <= 350줄, 전 함수 <= 120줄, Allowlist 0건 및 run_batch 직접 호출 0건을 검증합니다."""
    gui_root = ROOT_DIR / "plepa_gui"
    py_files = sorted(gui_root.rglob("*.py"))
    assert len(py_files) >= 15

    over_mod = []
    over_fn = []
    direct_run_batch = []
    for path in py_files:
        src = path.read_text(encoding="utf-8")
        lines = len(src.splitlines())
        rel = path.relative_to(ROOT_DIR).as_posix()
        if lines > 350:
            over_mod.append((rel, lines))
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                span = (node.end_lineno or node.lineno) - node.lineno + 1
                if span > 120:
                    over_fn.append((rel, node.name, span))
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr == "run_batch"
            ):
                direct_run_batch.append((rel, node.lineno))

    assert over_mod == [], f"350줄 초과 GUI 모듈 존재: {over_mod}"
    assert over_fn == [], f"120줄 초과 GUI 함수 존재: {over_fn}"
    assert direct_run_batch == [], f"GlobalJobManager 우회 run_batch 호출 발견: {direct_run_batch}"

    gui_mod_caps = [k for k in _MODULE_LINE_RATCHET_CAPS if k.startswith("plepa_gui/")]
    gui_fn_caps = [k for k, _ in _FUNCTION_LINE_RATCHET_CAPS if k.startswith("plepa_gui/")]
    assert gui_mod_caps == [], f"plepa_gui 모듈 Allowlist 잔여 항목: {gui_mod_caps}"
    assert gui_fn_caps == [], f"plepa_gui 함수 Allowlist 잔여 항목: {gui_fn_caps}"


def test_static_gui_assets_exist_and_render_cleanly(monkeypatch):
    """plepa_gui/static/ 6종 파일이 존재하고 플레이스홀더 누수나 f-string 중괄호 이스케이프 잔재가 없는지 검증합니다."""
    static_dir = ROOT_DIR / "plepa_gui" / "static"
    expected_files = (
        "retouch_editor.css",
        "retouch_editor.html",
        "retouch_editor.js",
        "mobile_viewer.css",
        "mobile_viewer.html",
        "mobile_viewer.js",
    )
    for fname in expected_files:
        fp = static_dir / fname
        assert fp.is_file(), f"정적 파일 누락: {fp}"
        assert len(fp.read_text(encoding="utf-8").strip()) > 0

    assert '<style id="plepa-retouch-css">' in retouch_editor.RETOUCH_EDITOR_CSS
    assert 'id="plepaRetouchModal"' in retouch_editor.RETOUCH_EDITOR_HTML
    rendered_script = retouch_editor.build_retouch_editor_script(
        on_saved_js="window.__SAVED__(savedPayload);",
        on_notify_js="window.__NOTIFY__(msg);",
    )
    assert "<script id=\"plepa-retouch-script\">" in rendered_script
    assert "window.__SAVED__(savedPayload);" in rendered_script
    assert "window.__NOTIFY__(msg);" in rendered_script
    for sentinel in ("__ON_SAVED_JS__", "__ON_NOTIFY_JS__", "{{", "}}"):
        assert sentinel not in rendered_script

    monkeypatch.setattr(
        mobile_viewer,
        "get_mobile_gallery_data",
        lambda roster=None: {
            "roster": roster or "campus",
            "rosters": ["campus", "oto"],
            "chars": [{"id": "aya", "name": "아야 (aya)", "short_name": "아야", "count": 1}],
            "items": [
                {
                    "char": "aya",
                    "char_name": "아야 (aya)",
                    "char_short_name": "아야",
                    "code": "000",
                    "label": "평상",
                    "filename": "aya_000_평상.webp",
                    "url": "/projects_static/campus/assets/aya/01_normal/aya_000_평상.webp",
                    "origin_url": "",
                    "rel_path": "campus/assets/aya/01_normal/aya_000_평상.webp",
                    "is_recent": True,
                    "is_new": True,
                    "mtime": 1700000000.0,
                    "qc_passed": True,
                    "qc_reason": None,
                }
            ],
            "total_missing": 0,
        },
    )
    html_doc = mobile_viewer.generate_mobile_viewer_html("campus")
    assert "<!DOCTYPE html>" in html_doc
    assert "function escapeHtml(str) {" in html_doc
    assert "function escapeHtml(str) {{" not in html_doc
    assert "aya (1)" not in html_doc
    assert "아야 (1)" in html_doc
    for leftover in (
        "__MOBILE_VIEWER_CSS__",
        "__MOBILE_VIEWER_JS__",
        "__DATA_JSON__",
        "__INITIAL_MODE__",
        "__ROSTER_OPTIONS_HTML__",
        "__CHAR_BUTTONS_HTML__",
        "__RETOUCH_EDITOR_CSS__",
        "__RETOUCH_EDITOR_HTML__",
        "__RETOUCH_SCRIPT_HTML__",
    ):
        assert leftover not in html_doc, f"미치환 템플릿 토큰 잔여: {leftover}"


def test_gui_public_facade_exports_intact():
    """분해 후에도 테스트 및 app.py가 참조하는 모든 공개 심볼과 페이지 엔트리포인트가 유지되는지 검증합니다."""
    assert api_routes_mod.api_router.prefix == "/api/assets"
    for sym in (
        "DeleteAssetRequest",
        "UndoAssetRequest",
        "RerollRequest",
        "FillMissingRequest",
        "RestoreOriginAssetRequest",
        "ReapplyCensorAssetRequest",
        "RetouchAssetRequest",
        "get_optional_mobile_token",
        "verify_optional_request_auth",
        "_validate_roster_name",
        "_resolve_safe_project_file",
    ):
        assert hasattr(api_routes_mod, sym), f"api_routes 공개 심볼 누락: {sym}"

    for mod, fn_names in (
        (gallery, ("render_gallery_page", "parse_manifest_items_map", "get_roster_gallery_pose_scope", "detect_best_default_roster")),
        (generate, ("render_generate_page",)),
        (characters, ("render_characters_page", "build_updated_character_schema")),
        (poses, ("render_poses_page", "SECTION_LABELS")),
        (pose_sets, ("render_pose_sets_page",)),
        (backgrounds, ("render_backgrounds_page",)),
        (settings, ("render_settings_page", "apply_settings_preset")),
        (mobile_viewer, ("render_mobile_viewer_page", "generate_mobile_viewer_html", "get_mobile_gallery_data", "_short_char_label")),
    ):
        for fn_name in fn_names:
            assert hasattr(mod, fn_name), f"{mod.__name__} 공개 심볼 누락: {fn_name}"


def test_gallery_thumb_cache_filter_html_grid_and_2d_nav(tmp_path, monkeypatch):
    """/api/thumb 280px 캐시·경로 검증, 하이브리드 포즈 필터, 단일 HTML 그리드, 2D 라이트박스 이동을 검증합니다."""
    import asyncio
    from fastapi import HTTPException
    from PIL import Image
    import plepa_gui.thumb_cache as tc
    from plepa_engine.models import PoseEntry
    from plepa_gui.pages.gallery_parts.filter_logic import (
        apply_persisted_filter_state,
        extract_persisted_filter_state,
        filter_matrix_pose_codes,
        paginate_items,
        resolve_visible_matrix_codes,
    )
    from plepa_gui.pages.gallery_parts.html_grid import build_matrix_html
    from plepa_gui.pages.gallery_parts.lightbox import _step_nav_grid

    # 1. /api/thumb 리사이즈 + 캐시 + 경로 탈출 차단 검증
    proj_dir = tmp_path / "projects"
    cache_dir = tmp_path / "thumb_cache"
    img_dir = proj_dir / "demo" / "assets" / "aya" / "01_normal"
    img_dir.mkdir(parents=True)
    img_p = img_dir / "aya_020_윙크브이.webp"
    Image.new("RGB", (832, 1216), (220, 120, 140)).save(img_p, "WEBP")

    monkeypatch.setattr(tc, "PROJECTS_DIR", proj_dir)
    monkeypatch.setattr(tc, "THUMB_CACHE_DIR", cache_dir)
    out_thumb = asyncio.run(tc.get_or_create_thumbnail("demo/assets/aya/01_normal/aya_020_윙크브이.webp", width=280))
    assert out_thumb.is_file()
    with Image.open(out_thumb) as th:
        assert th.width == 280
        assert th.height == 409
    try:
        asyncio.run(tc.get_or_create_thumbnail("../secret.webp", width=280))
        raise AssertionError("경로 탈출 차단 실패")
    except HTTPException as exc:
        assert exc.status_code == 400

    # 2. 하이브리드 포즈 필터·핀·페이지네이션·localStorage 직렬화 검증
    all_poses = {
        "000": PoseEntry(code="000", section="emotions", label="평상", prompt="neutral"),
        "020": PoseEntry(code="020", section="poses", label="윙크브이", prompt="wink"),
        "025": PoseEntry(code="025", section="poses", label="소파유혹", prompt="sofa"),
        "088": PoseEntry(code="088", section="h_scenes", label="후배위", prompt="doggy"),
    }
    scope = {
        "char_counts": {"aya": 2},
        "existing_codes": ["000", "020"],
        "matched_codes_by_set": {"all": ["000", "020"]},
        "set_options": {"all": "전체 (2종)"},
    }
    st = {
        "selected_chars": ["aya"],
        "pose_set": "all",
        "pose_section": "all",
        "search_query": "020,088",
        "picked_codes": [],
        "pinned_codes": ["020"],
        "pin_only": False,
        "status_filter": "all",
        "thumb_size": "lg",
    }
    assert filter_matrix_pose_codes(st, scope, all_poses) == ["020", "088"]
    st["status_filter"] = "missing"
    missing_candidates = filter_matrix_pose_codes(st, scope, all_poses)
    assert missing_candidates == ["020", "088"]
    assert resolve_visible_matrix_codes(missing_candidates, [{"prefix": "aya", "cells": {"020": img_p}}], st) == ["088"]
    st.update({"status_filter": "generated", "search_query": "", "pin_only": True})
    assert filter_matrix_pose_codes(st, scope, all_poses) == ["020"]
    page_items, cur_p, tot_p = paginate_items(["000", "020", "025", "088"], page=2, page_size=2)
    assert (page_items, cur_p, tot_p) == (["025", "088"], 2, 2)

    persisted = extract_persisted_filter_state(st)
    restored = {"selected_chars": [], "pinned_codes": [], "pin_only": False}
    assert apply_persisted_filter_state(restored, persisted, scope) is True
    assert restored["pinned_codes"] == ["020"]
    assert restored["thumb_size"] == "lg"

    # 3. 단일 HTML 매트릭스 + lazy/content-visibility + 2D 네비게이션 검증
    img_025 = img_dir / "aya_025_소파유혹.webp"
    img_b_020 = proj_dir / "demo" / "assets" / "har" / "01_normal" / "har_020_윙크브이.webp"
    img_b_020.parent.mkdir(parents=True, exist_ok=True)
    img_025.write_bytes(img_p.read_bytes())
    img_b_020.write_bytes(img_p.read_bytes())

    monkeypatch.setattr("plepa_gui.pages.gallery_parts.html_grid.PROJECTS_DIR", proj_dir)
    monkeypatch.setattr("plepa_gui.pages.gallery_parts.data_helpers.PROJECTS_DIR", proj_dir)
    rows = [
        {"prefix": "aya", "variant_key": "", "variant_desc": "", "cells": {"020": img_p, "025": img_025}},
        {"prefix": "har", "variant_key": "", "variant_desc": "", "cells": {"020": img_b_020}},
    ]
    html_str, paths, _ = build_matrix_html(rows, ["020", "025"], all_poses, {"aya": "아야", "har": "하루"}, {}, "code_asc", ["020"], {}, thumb_size="lg")
    assert len(paths) == 3
    assert "thumb-lg" in html_str
    assert 'loading="lazy" decoding="async"' in html_str
    assert "/api/thumb?rel=" in html_str
    assert 'data-cell-idx="0"' in html_str
    assert 'data-pin-code="020"' in html_str

    nav_grid = {"rows": rows, "codes": ["020", "025"]}
    assert _step_nav_grid(nav_grid, img_p, 0, 1) == img_025
    assert _step_nav_grid(nav_grid, img_p, 1, 0) == img_b_020


def test_restore_file_from_origin_updates_mtime_and_lightbox_refresh(tmp_path: Path, monkeypatch):
    """원본 복원 시 mtime이 현재 시각으로 갱신되고 라이트박스 이미지 HTML 컨텐츠가 동기화되는지 검증합니다."""
    import os
    from plepa_engine.services.asset_helpers import restore_file_from_origin
    from plepa_gui.pages.gallery_parts.lightbox import _build_lightbox_img_markup, _refresh_lightbox_img

    origin_dir = tmp_path / "assets" / "ria_origin" / "02_h_scenes"
    asset_dir = tmp_path / "assets" / "ria" / "02_h_scenes"
    origin_dir.mkdir(parents=True)
    asset_dir.mkdir(parents=True)

    src_file = origin_dir / "ria_334_구강.webp"
    dst_file = asset_dir / "ria_334_구강.webp"
    src_file.write_bytes(b"RAW_ORIGIN_BYTES")
    dst_file.write_bytes(b"CENSORED_BYTES")

    old_mtime = 1700000000.0
    os.utime(src_file, (old_mtime, old_mtime))

    ok = restore_file_from_origin(tmp_path / "assets" / "ria_origin", tmp_path / "assets" / "ria", "ria", "334", "02_h_scenes")
    assert ok is True
    assert dst_file.read_bytes() == b"RAW_ORIGIN_BYTES"
    assert dst_file.stat().st_mtime > old_mtime + 1000

    captured_html: list[str] = []
    captured_js: list[str] = []

    class DummyHtml:
        def set_content(self, content: str) -> None:
            captured_html.append(content)

    monkeypatch.setattr("plepa_gui.pages.gallery_parts.lightbox.ui.run_javascript", lambda code: captured_js.append(code))
    curr = {"path": dst_file, "url": "/projects_static/demo/ria_334_%EA%B5%AC%EA%B0%95.webp?t=99999"}
    _refresh_lightbox_img([dst_file], {"idx": 0}, curr, lambda _p: curr["url"], preload=False, img_html=DummyHtml())

    assert len(captured_html) == 1
    assert 'src="/projects_static/demo/ria_334_%EA%B5%AC%EA%B0%95.webp?t=99999"' in captured_html[0]
    assert captured_html[0] == _build_lightbox_img_markup(curr["url"], dst_file.name)
    assert len(captured_js) == 1
    assert "plepaLightboxImg" in captured_js[0]


def test_visible_file_watch_detects_external_overwrite(tmp_path: Path):
    """화면 표시 파일의 외부 덮어쓰기 시 첫 스캔 무발생, 변경 후 1회 썸네일/라이트박스 갱신, 미변경 시 재발생 0회를 검증합니다."""
    import os
    from plepa_gui.pages.gallery_parts.file_watch import sync_visible_file_changes

    proj_dir = tmp_path / "projects"
    img_p = proj_dir / "demo" / "assets" / "ria" / "02_h_scenes" / "ria_334_구강.webp"
    img_p.parent.mkdir(parents=True)
    img_p.write_bytes(b"V1_IMG")
    os.utime(img_p, (1700000000.0, 1700000000.0))

    active_view = {"items": [img_p]}
    seen_sigs: dict[Path, tuple[int, int]] = {}
    thumb_calls: list[tuple[str, int]] = []
    lb_calls: list[dict] = []
    lb_cb = {"fn": lambda payload: lb_calls.append(payload)}

    # 1차 호출: 기준값 등록만 수행 (콜백 0회)
    assert sync_visible_file_changes(active_view, seen_sigs, proj_dir, lambda r, t: thumb_calls.append((r, t)), lb_cb) == []
    assert thumb_calls == []
    assert lb_calls == []

    # 2차 호출: 외부 편집 덮어쓰기 후 변경 감지 (1회씩)
    img_p.write_bytes(b"V2_EDITED_BY_USER")
    os.utime(img_p, (1700000500.0, 1700000500.0))
    changed = sync_visible_file_changes(active_view, seen_sigs, proj_dir, lambda r, t: thumb_calls.append((r, t)), lb_cb)
    expected_rel = "demo/assets/ria/02_h_scenes/ria_334_구강.webp"
    assert changed == [expected_rel]
    assert len(thumb_calls) == 1 and thumb_calls[0][0] == expected_rel
    assert len(lb_calls) == 1 and lb_calls[0]["rel_path"] == expected_rel and lb_calls[0]["skip_thumb"] is True

    # 3차 호출: 추가 변경 없을 때 무발생
    assert sync_visible_file_changes(active_view, seen_sigs, proj_dir, lambda r, t: thumb_calls.append((r, t)), lb_cb) == []
    assert len(thumb_calls) == 1
    assert len(lb_calls) == 1
