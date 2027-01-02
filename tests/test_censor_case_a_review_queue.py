"""Tests for Case A review-queue routing in plepa_engine.censor."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
from PIL import Image

import plepa_engine.censor as censor


def _make_skin_img(w: int = 400, h: int = 600) -> Image.Image:
    return Image.new("RGB", (w, h), color=(240, 195, 175))


def _poly_for_box(box):
    x1, y1, x2, y2 = box
    return np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.int32)


def test_is_case_a_review_only_defaults_and_env(monkeypatch):
    monkeypatch.delenv("PLEPA_CENSOR_CASE_A_REVIEW_ONLY", raising=False)
    assert censor.is_case_a_review_only() is True
    assert censor.is_case_a_review_only(False) is False

    for val in ("0", "false", "OFF", "no"):
        monkeypatch.setenv("PLEPA_CENSOR_CASE_A_REVIEW_ONLY", val)
        assert censor.is_case_a_review_only() is False
        assert censor.is_case_a_review_only(True) is True

    monkeypatch.setenv("PLEPA_CENSOR_CASE_A_REVIEW_ONLY", "1")
    assert censor.is_case_a_review_only() is True


def test_case_a_solo_routes_to_review_queue_by_default(monkeypatch, tmp_path: Path):
    img = _make_skin_img()
    box = (120, 260, 220, 380)
    queue_file = tmp_path / "case_a_queue.jsonl"
    monkeypatch.delenv("PLEPA_CENSOR_CASE_A_REVIEW_ONLY", raising=False)
    monkeypatch.setenv("PLEPA_CENSOR_REVIEW_QUEUE_PATH", str(queue_file))
    monkeypatch.setattr(censor, "get_custom_censor_seg_model", lambda: object())
    monkeypatch.setattr(censor, "_detect_target_candidates", lambda *a, **kw: [])
    monkeypatch.setattr(
        censor,
        "_infer_custom_censor_seg_items",
        lambda *a, **kw: [(box, "penis", 0.30, _poly_for_box(box))],
    )

    sink = []
    boxes, seg_mask, fallback, priors, ctxs = censor._resolve_hybrid_targets_with_priors(
        img, targets=("penis",), pose_code="509", roster="trio_love", review_sink=sink,
    )
    assert boxes == []
    assert seg_mask is None and fallback is None and priors is None and ctxs is None
    assert len(sink) == 1 and sink[0]["route"] == "caseA_solo"
    assert sink[0]["pose_code"] == "509" and sink[0]["roster"] == "trio_love"
    assert queue_file.is_file()
    saved = [json.loads(ln) for ln in queue_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(saved) == 1 and saved[0]["bbox"] == list(box)

    # Disabling via env restores legacy Case A solo adoption
    monkeypatch.setenv("PLEPA_CENSOR_CASE_A_REVIEW_ONLY", "0")
    sink2 = []
    boxes2, _, _, priors2, _ = censor._resolve_hybrid_targets_with_priors(
        img, targets=("penis",), review_sink=sink2,
    )
    assert len(boxes2) == 1 and boxes2[0][0] == box
    assert priors2 is not None and len(priors2) == 1
    assert sink2 == []


def test_case_a_secondary_routes_to_review_queue(monkeypatch):
    img = _make_skin_img()
    deep_box = (80, 180, 180, 300)
    sec_box = (240, 220, 340, 340)
    monkeypatch.delenv("PLEPA_CENSOR_CASE_A_REVIEW_ONLY", raising=False)
    monkeypatch.setattr(censor, "get_custom_censor_seg_model", lambda: object())
    monkeypatch.setattr(censor, "_detect_target_candidates", lambda *a, **kw: [(deep_box, "penis", 0.65)])
    monkeypatch.setattr(
        censor,
        "_infer_custom_censor_seg_items",
        lambda *a, **kw: [(sec_box, "penis", 0.45, _poly_for_box(sec_box))],
    )

    sink = []
    boxes, _, _, _, _ = censor._resolve_hybrid_targets_with_priors(
        img, targets=("penis",), hand_boxes=[], review_sink=sink,
    )
    assert [b[0] for b in boxes] == [deep_box]
    assert len(sink) == 1 and sink[0]["route"] == "caseA_secondary" and sink[0]["bbox"] == list(sec_box)

    boxes_legacy, _, _, _, _ = censor._resolve_hybrid_targets_with_priors(
        img, targets=("penis",), hand_boxes=[], case_a_review_only=False,
    )
    assert len(boxes_legacy) == 2


def test_fastpath_and_ab_consensus_unaffected(monkeypatch):
    img = _make_skin_img()
    box = (120, 200, 240, 360)
    monkeypatch.delenv("PLEPA_CENSOR_CASE_A_REVIEW_ONLY", raising=False)
    monkeypatch.setattr(censor, "get_custom_censor_seg_model", lambda: object())

    # 1. Fast path >= 0.92
    monkeypatch.setattr(censor, "_detect_target_candidates", lambda *a, **kw: [])
    monkeypatch.setattr(
        censor,
        "_infer_custom_censor_seg_items",
        lambda *a, **kw: [(box, "penis", 0.95, _poly_for_box(box))],
    )
    sink = []
    boxes, seg_mask, _, _, _ = censor._resolve_hybrid_targets_with_priors(img, review_sink=sink)
    assert len(boxes) == 1 and seg_mask is not None and sink == []

    # 2. A + B consensus
    monkeypatch.setattr(censor, "_detect_target_candidates", lambda *a, **kw: [(box, "penis", 0.62)])
    monkeypatch.setattr(
        censor,
        "_infer_custom_censor_seg_items",
        lambda *a, **kw: [(box, "penis", 0.42, _poly_for_box(box))],
    )
    sink2 = []
    boxes2, _, _, priors2, _ = censor._resolve_hybrid_targets_with_priors(img, hand_boxes=[], review_sink=sink2)
    assert len(boxes2) == 1 and priors2 is not None and priors2[0] is not None and sink2 == []
