"""Tests for candidate_ledger and ledger_crops."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image

from plepa_engine.censor import candidate_ledger as cl
from plepa_engine.censor.ledger_crops import compute_square_crop_box, save_candidate_crops


def _poly(box):
    x1, y1, x2, y2 = box
    return np.array([[x1, y1], [x2, y1], [x2, y2], [x1, y2]], dtype=np.float32)


def test_compute_square_crop_box_clamping_and_min_size():
    # Edge clamping
    bx = compute_square_crop_box((0, 0, 60, 80), 400, 600, scale_factor=1.3)
    assert bx[0] == 0 and bx[1] == 0 and (bx[2] - bx[0]) == (bx[3] - bx[1]) == 104

    # 3.0x min_size=320 clamped to width if needed
    bx2 = compute_square_crop_box((100, 200, 140, 240), 400, 600, scale_factor=3.0, min_size=320)
    assert (bx2[2] - bx2[0]) == 320 and (bx2[3] - bx2[1]) == 320
    assert 0 <= bx2[0] < bx2[2] <= 400 and 0 <= bx2[1] < bx2[3] <= 600

    # Larger than shorter image side
    bx3 = compute_square_crop_box((50, 50, 100, 100), 200, 500, scale_factor=3.0, min_size=320)
    assert bx3[0] == 0 and bx3[2] == 200 and (bx3[3] - bx3[1]) == 320


def test_classify_candidate_route_all_six_branches():
    skin = np.full((600, 400), 255, dtype=np.uint8)
    base_cand = {
        "bbox": (120, 240, 220, 360), "label": "penis", "conf_b": 0.35,
        "poly_pts": _poly((120, 240, 220, 360)).astype(np.int32),
        "would_pass_models_prefilter": True, "nms_suppressed": False,
    }
    no_hands = lambda: []

    # 1. prefilter_drop
    c_drop = {**base_cand, "would_pass_models_prefilter": False}
    r, pca, *_ = cl.classify_candidate_route(c_drop, has_fastpath=False, deep_cands=[], eff_skin=skin, img_w=400, img_h=600, get_hands_fn=no_hands)
    assert r == "prefilter_drop" and pca is False

    # 2. fastpath
    c_fp = {**base_cand, "conf_b": 0.94}
    r, pca, *_ = cl.classify_candidate_route(c_fp, has_fastpath=True, deep_cands=[], eff_skin=skin, img_w=400, img_h=600, get_hands_fn=no_hands)
    assert r == "fastpath" and pca is False

    # 3. ab_consensus
    deep_match = [((130, 245, 225, 365), "penis", 0.62)]
    r, pca, iou, _, ca = cl.classify_candidate_route(base_cand, has_fastpath=False, deep_cands=deep_match, eff_skin=skin, img_w=400, img_h=600, get_hands_fn=no_hands)
    assert r == "ab_consensus" and iou > 0.5 and ca == 0.62 and pca is False

    # 4. caseA_solo
    r, pca, *_ = cl.classify_candidate_route(base_cand, has_fastpath=False, deep_cands=[], eff_skin=skin, img_w=400, img_h=600, get_hands_fn=no_hands)
    assert r == "caseA_solo" and pca is True

    # 5. caseA_secondary
    deep_far = [((20, 120, 90, 200), "penis", 0.65)]
    c_sec = {**base_cand, "conf_b": 0.48}
    r, pca, *_ = cl.classify_candidate_route(c_sec, has_fastpath=False, deep_cands=deep_far, eff_skin=skin, img_w=400, img_h=600, get_hands_fn=no_hands)
    assert r == "caseA_secondary" and pca is True

    # 6. below_caseA
    c_low = {**base_cand, "conf_b": 0.12}
    r, pca, *_ = cl.classify_candidate_route(c_low, has_fastpath=False, deep_cands=[], eff_skin=skin, img_w=400, img_h=600, get_hands_fn=no_hands)
    assert r == "below_caseA" and pca is False


def test_scan_images_to_ledger_and_label_roundtrip(tmp_path: Path, monkeypatch):
    img_dir = tmp_path / "jny_origin" / "02_h_scenes"
    img_dir.mkdir(parents=True)
    img_path = img_dir / "jny_509_샤워_후배위.webp"
    Image.new("RGB", (400, 600), color=(240, 195, 175)).save(img_path, "WEBP")

    # Save crops direct sanity check
    out_dir = tmp_path / "ledger"
    m = np.zeros((600, 400), dtype=np.uint8)
    m[250:350, 130:210] = 255
    save_candidate_crops(Image.open(img_path), (130, 250, 210, 350), m, out_dir / "t.jpg", out_dir / "c.jpg")
    assert (out_dir / "t.jpg").is_file() and (out_dir / "c.jpg").is_file()

    class _FakeSeg:
        def __call__(self, img, **kw):
            return [SimpleNamespace(
                masks=SimpleNamespace(xy=[_poly((130, 250, 210, 350)), _poly((20, 20, 50, 40))]),
                boxes=SimpleNamespace(
                    xyxy=np.array([[130, 250, 210, 350], [20, 20, 50, 40]], dtype=np.float32),
                    conf=np.array([0.28, 0.09], dtype=np.float32),
                    cls=np.array([0, 0], dtype=np.float32),
                ),
                names={0: "penis"},
            )]

    monkeypatch.setattr(cl, "get_custom_censor_seg_model", lambda: _FakeSeg())
    monkeypatch.setattr(cl, "_detect_target_candidates", lambda *a, **kw: [])

    summary = cl.scan_images_to_ledger([img_path], out_dir, roster="trio_love")
    assert summary["images_total"] == 1 and summary["images_error"] == 0
    assert summary["images_with_case_a"] == 1 and summary["images_with_case_a_solo"] == 1
    assert summary["candidates_total"] == 2
    assert summary["route_counts"]["caseA_solo"] == 1
    assert summary["route_counts"]["prefilter_drop"] == 1

    jsonl = out_dir / "candidates.jsonl"
    rows = cl.load_ledger(jsonl)
    assert len(rows) == 2
    cid = rows[0]["candidate_id"]
    assert (out_dir / rows[0]["mask_path"]).is_file()
    assert (out_dir / rows[0]["crop_tight_path"]).is_file()
    assert (out_dir / rows[0]["crop_ctx_path"]).is_file()

    updated = cl.update_candidate_label(jsonl, cid, 0, "side")
    assert updated["label"] == 0 and updated["fp_type"] == "side"
    reloaded = cl.load_ledger(jsonl)
    assert next(r for r in reloaded if r["candidate_id"] == cid)["label"] == 0
