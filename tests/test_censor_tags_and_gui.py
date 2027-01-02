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
