"""Tests for invisible censor tags (.censor_tags.json) and gallery 검열 확인 view."""

from __future__ import annotations

import json
from pathlib import Path

from plepa_engine.services import censor_tags as ct_mod
from plepa_gui.pages.gallery_parts.censor_view import (
    build_censor_grid_html,
    filter_censor_items,
)


def _make_fake_roster(tmp_path: Path, monkeypatch) -> str:
    roster = "fake_censor_work"
    assets = tmp_path / roster / "assets"
    (assets / "mna" / "01_normal").mkdir(parents=True)
    (assets / "mna" / "02_h_scenes").mkdir(parents=True)
    (assets / "mna_origin" / "02_h_scenes").mkdir(parents=True)
    (assets / "trio" / "mna_ryn").mkdir(parents=True)
    (assets / "trio_origin" / "mna_ryn").mkdir(parents=True)
    (assets / "_legacy" / "2027-01-02" / "mna" / "02_h_scenes").mkdir(parents=True)

    # Normal exempt image
    (assets / "mna" / "01_normal" / "mna_001_미소.webp").write_bytes(b"normal-bytes")
    # Censored solo (different bytes from origin -> applied)
    (assets / "mna_origin" / "02_h_scenes" / "mna_548_알몸_파이즈리.webp").write_bytes(b"orig-548")
    (assets / "mna" / "02_h_scenes" / "mna_548_알몸_파이즈리.webp").write_bytes(b"censored-548")
    # Pending solo (same bytes as origin -> pending)
    (assets / "mna_origin" / "02_h_scenes" / "mna_549_알몸_이라마치오.webp").write_bytes(b"same-549")
    (assets / "mna" / "02_h_scenes" / "mna_549_알몸_이라마치오.webp").write_bytes(b"same-549")
    # Legacy archive must be excluded
    (assets / "_legacy" / "2027-01-02" / "mna" / "02_h_scenes" / "mna_548_알몸_파이즈리.webp").write_bytes(b"legacy")
    # 3P censored (different bytes -> applied)
    (assets / "trio_origin" / "mna_ryn" / "mna_ryn_01_사복_더블펠라.webp").write_bytes(b"orig-3p")
    (assets / "trio" / "mna_ryn" / "mna_ryn_01_사복_더블펠라.webp").write_bytes(b"censored-3p")
    # 3P pending (no origin yet, keyword match)
    (assets / "trio" / "mna_ryn" / "mna_ryn_02_바니_더블펠라절정.webp").write_bytes(b"uncen-3p")

    monkeypatch.setattr(ct_mod, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(ct_mod, "_load_pack_censor_required_codes", lambda r: {"548", "549"})
    return roster


def test_censor_tags_index_and_filters(tmp_path: Path, monkeypatch):
    roster = _make_fake_roster(tmp_path, monkeypatch)
    summary = ct_mod.build_censor_tags_index(roster)
    assert summary["total_targets"] == 4
    assert summary["applied_count"] == 2
    assert summary["pending_count"] == 2

    idx_file = tmp_path / roster / "assets" / ct_mod.TAGS_FILENAME
    assert idx_file.is_file()
    raw = json.loads(idx_file.read_text(encoding="utf-8"))
    assert "mna/01_normal/mna_001_미소.webp" not in raw["tags"]

    items = ct_mod.scan_censor_items(roster)
    assert len(filter_censor_items(items, {"censor_status_filter": "pending"})) == 2
    assert len(filter_censor_items(items, {"censor_status_filter": "applied"})) == 2
    assert len(filter_censor_items(items, {"censor_scope_filter": "trio"})) == 2
    assert len(filter_censor_items(items, {"censor_scope_filter": "solo", "censor_query": "548"})) == 1


def test_censor_grid_html_badges(tmp_path: Path, monkeypatch):
    roster = _make_fake_roster(tmp_path, monkeypatch)
    monkeypatch.setattr("plepa_gui.pages.gallery_parts.censor_view.PROJECTS_DIR", tmp_path)
    items = ct_mod.scan_censor_items(roster)
    html_out = build_censor_grid_html(items, {}, start_idx=0)
    assert "검열됨" in html_out
    assert "미검열·확인" in html_out
    assert "data-cell-idx=\"0\"" in html_out
    assert "3P" in html_out


def test_censor_target_section_chip_filters_matrix():
    from types import SimpleNamespace
    from plepa_gui.pages.gallery_parts.filter_logic import (
        filter_matrix_pose_codes,
        get_available_section_chips,
    )
    from plepa_gui.pages.gallery_parts.pack_filters import CENSOR_TARGET_KEY

    all_poses = {
        "001": SimpleNamespace(label="미소", section="pack_pose", flags={"pack": {"group": "사복", "censor": "none"}}),
        "541": SimpleNamespace(label="알몸_후배위", section="pack_pose", flags={"pack": {"group": "성인_알몸", "censor": "required"}}),
        "548": SimpleNamespace(label="알몸_파이즈리", section="pack_pose", flags={"pack": {"group": "성인_알몸", "censor": "required"}}),
    }
    chips = get_available_section_chips(["001", "541", "548"], all_poses)
    chip_keys = [k for k, _, _ in chips]
    assert chip_keys[0] == "all"
    assert chip_keys[1] == CENSOR_TARGET_KEY
    assert next(cnt for k, _, cnt in chips if k == CENSOR_TARGET_KEY) == 2

    scope = {"existing_codes": ["001", "541", "548"], "expected_codes": ["001", "541", "548"], "matched_codes_by_set": {}}
    filtered = filter_matrix_pose_codes({"status_filter": "generated", "pose_section": CENSOR_TARGET_KEY}, scope, all_poses)
    assert filtered == ["541", "548"]


def test_gallery_reroll_auto_qc_defaults_off_and_persists(monkeypatch, tmp_path: Path):
    import asyncio
    from plepa_gui.pages.gallery_parts import filter_logic, gallery_persist, lightbox_actions

    scope = {"char_counts": {"hru": 1}, "existing_codes": ["001"], "set_options": {"all": "전체"}, "all_poses": {}}
    state = gallery_persist.build_initial_gallery_state("fake_work", scope, {})
    assert state["reroll_auto_qc"] is False

    state["reroll_auto_qc"] = True
    saved = filter_logic.extract_persisted_filter_state(state)
    assert saved["reroll_auto_qc"] is True
    restored = gallery_persist.build_initial_gallery_state("fake_work", scope, {})
    assert filter_logic.apply_persisted_filter_state(restored, saved, scope) is True
    assert restored["reroll_auto_qc"] is True

    saved["reroll_auto_qc"] = False
    assert filter_logic.apply_persisted_filter_state(restored, saved, scope) is True
    assert restored["reroll_auto_qc"] is False

    asset_path = tmp_path / "fake_work" / "assets" / "hru" / "01_normal" / "hru_001_인사.webp"
    asset_path.parent.mkdir(parents=True)
    asset_path.write_bytes(b"img")
    monkeypatch.setattr(lightbox_actions, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(lightbox_actions, "pair_reroll_cast", lambda *a, **k: (None, ""))
    monkeypatch.setattr(lightbox_actions.ui, "notify", lambda *a, **k: None)

    captured = []

    def _fake_enqueue(params, label="", on_complete=None):
        captured.append(params)
        on_complete([], "stop")
        return True, 1

    async def _direct(fn, *a, **k):
        return fn(*a, **k)

    monkeypatch.setattr(lightbox_actions.global_job_manager, "enqueue_job", _fake_enqueue)
    monkeypatch.setattr(lightbox_actions.run, "io_bound", _direct)

    for st_val, exp_qc, exp_retries in (({}, False, 0), ({"reroll_auto_qc": False}, False, 0), ({"reroll_auto_qc": True}, True, 3)):
        ctx = {"state": {"roster": "fake_work", **st_val}, "sync_queue_panel": lambda *_: None}
        asyncio.run(lightbox_actions.enqueue_lightbox_reroll("hru", "001", False, asset_path, ctx))
        assert captured[-1].auto_qc is exp_qc
        assert captured[-1].max_retries == exp_retries


def test_mobile_reroll_auto_qc_toggle_and_api_override(monkeypatch):
    from types import SimpleNamespace
    from plepa_gui import api_file_ops
    from plepa_gui.api_schemas import RerollRequest
    from plepa_gui.pages import mobile_viewer

    monkeypatch.setattr(
        mobile_viewer,
        "get_mobile_gallery_data",
        lambda roster="fake": {"roster": roster, "rosters": [roster], "chars": [], "items": [], "total_missing": 0},
    )
    html_out = mobile_viewer.generate_mobile_viewer_html("fake")
    assert 'id="rerollAutoQcToggle"' in html_out
    assert "getMobileRerollAutoQc()" in html_out

    jobs = []
    manager = SimpleNamespace(enqueue_job=lambda params, label="": (jobs.append(params) or True, 1))
    conf = SimpleNamespace(get_config=lambda: {"auto_qc": True})
    monkeypatch.setattr(api_file_ops, "pair_reroll_cast", lambda *a, **k: (None, ""))

    api_file_ops.enqueue_reroll_job(RerollRequest(char="hru", code="001", roster="fake", auto_qc=False), "fake", conf, manager)
    assert jobs[-1].auto_qc is False and jobs[-1].max_retries == 0

    api_file_ops.enqueue_reroll_job(RerollRequest(char="hru", code="001", roster="fake", auto_qc=True), "fake", conf, manager)
    assert jobs[-1].auto_qc is True and jobs[-1].max_retries == 3
