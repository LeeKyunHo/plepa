"""Tests for /censor-ledger UI helpers, safe asset resolution, and route registration."""

from __future__ import annotations

from pathlib import Path

from plepa_gui.app import app as nicegui_app
from plepa_gui.pages.censor_ledger import (
    compute_ledger_stats,
    filter_ledger_rows,
    resolve_safe_ledger_asset,
)


def _sample_rows():
    return [
        {"candidate_id": "a__0", "character": "jny", "route": "caseA_solo", "would_pass_case_a": True, "conf_b": 0.28, "label": None, "fp_type": None},
        {"candidate_id": "b__0", "character": "sra", "route": "ab_consensus", "would_pass_case_a": False, "conf_b": 0.65, "label": 1, "fp_type": None},
        {"candidate_id": "c__0", "character": "jny", "route": "caseA_secondary", "would_pass_case_a": True, "conf_b": 0.42, "label": 0, "fp_type": "side"},
        {"candidate_id": "d__0", "character": "yri", "route": "fastpath", "would_pass_case_a": False, "conf_b": 0.95, "label": -1, "fp_type": None},
        {"candidate_id": "e__0", "character": "srn", "route": "below_caseA", "would_pass_case_a": False, "conf_b": 0.14, "label": None, "fp_type": None},
    ]


def test_filter_and_stats_helpers():
    rows = _sample_rows()
    assert [r["candidate_id"] for r in filter_ledger_rows(rows, status_filter="unlabeled")] == ["a__0", "e__0"]
    assert [r["candidate_id"] for r in filter_ledger_rows(rows, status_filter="all", route_filter="caseA")] == ["a__0", "c__0"]
    assert [r["candidate_id"] for r in filter_ledger_rows(rows, status_filter="all", route_filter="below_caseA")] == ["e__0"]
    assert [r["candidate_id"] for r in filter_ledger_rows(rows, status_filter="all", route_filter="mid_conf")] == ["a__0", "b__0", "c__0", "e__0"]
    assert [r["candidate_id"] for r in filter_ledger_rows(rows, status_filter="all", char_filter="jny")] == ["a__0", "c__0"]
    assert [r["candidate_id"] for r in filter_ledger_rows(rows, status_filter="pos")] == ["b__0"]
    assert [r["candidate_id"] for r in filter_ledger_rows(rows, status_filter="neg")] == ["c__0"]
    assert [r["candidate_id"] for r in filter_ledger_rows(rows, status_filter="ambiguous")] == ["d__0"]

    stats = compute_ledger_stats(rows)
    assert stats["total"] == 5 and stats["labeled"] == 3 and stats["unlabeled"] == 2
    assert stats["pos"] == 1 and stats["neg"] == 1 and stats["ambiguous"] == 1
    assert stats["case_a"] == 2 and stats["fp_types"] == {"side": 1}


def test_resolve_safe_ledger_asset_blocks_traversal(tmp_path: Path):
    crops = tmp_path / "crops"
    crops.mkdir()
    ok = crops / "a_13x.jpg"
    ok.write_bytes(b"jpg")
    outside = tmp_path / "secret.jpg"
    outside.write_bytes(b"nope")

    assert resolve_safe_ledger_asset(tmp_path, "crops/a_13x.jpg") == ok.resolve()
    assert resolve_safe_ledger_asset(tmp_path, "../secret.jpg") is None
    assert resolve_safe_ledger_asset(tmp_path, "crops/../secret.jpg") is None
    assert resolve_safe_ledger_asset(tmp_path, "secret.jpg") is None
    assert resolve_safe_ledger_asset(tmp_path, "crops/missing.jpg") is None


def test_censor_ledger_routes_registered():
    paths = {getattr(r, "path", None) for r in nicegui_app.routes}
    assert "/censor-ledger" in paths
    assert "/api/censor-ledger/asset" in paths


def test_render_header_signature_matches_ledger_call():
    import inspect
    from plepa_gui.components.header import render_header

    sig = inspect.signature(render_header)
    assert "current_page" in sig.parameters
    sig.bind(current_page="/censor-ledger")
