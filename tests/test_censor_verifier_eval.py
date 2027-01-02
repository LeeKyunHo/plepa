"""Tests for plepa_engine.censor.verifier_eval."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

from plepa_engine.censor import verifier_eval as ve


def test_mask_pool_shape_and_values():
    grid = np.zeros((4, 4, 3), dtype=np.float32)
    grid[1:3, 1:3, 0] = 10.0  # inner
    grid[:, :, 1] = 2.0       # everywhere
    mask = np.zeros((4, 4), dtype=np.float32)
    mask[1:3, 1:3] = 1.0

    vec = ve.mask_pool(grid, mask, ring=1)
    assert vec.shape == (9,)
    assert np.isclose(vec[0], 10.0) and np.isclose(vec[1], 2.0)  # inner avg
    assert np.isclose(vec[3], 0.0) and np.isclose(vec[4], 2.0)   # outer ring avg
    assert np.isclose(vec[6], 10.0) and np.isclose(vec[7], 0.0)  # diff

    # Empty mask fallback does not raise or NaN
    vec_empty = ve.mask_pool(grid, np.zeros((4, 4), dtype=np.float32), ring=1)
    assert vec_empty.shape == (9,) and np.all(np.isfinite(vec_empty))


def test_filter_unique_eval_rows_removes_ambiguous_and_nms_dup():
    rows = [
        {"candidate_id": "i1__0", "image_id": "i1", "character": "a", "route": "ab_consensus",
         "would_pass_models_prefilter": True, "bbox": [100, 100, 200, 200], "label": 1},
        {"candidate_id": "i1__1", "image_id": "i1", "character": "a", "route": "prefilter_drop",
         "would_pass_models_prefilter": False, "bbox": [105, 105, 195, 195], "label": 1},
        {"candidate_id": "i1__2", "image_id": "i1", "character": "a", "route": "prefilter_drop",
         "would_pass_models_prefilter": False, "bbox": [10, 10, 40, 40], "label": 0},
        {"candidate_id": "i1__3", "image_id": "i1", "character": "a", "route": "caseA_solo",
         "would_pass_models_prefilter": True, "bbox": [300, 300, 380, 380], "label": -1},
    ]
    kept, stats = ve.filter_unique_eval_rows(rows)
    assert [r["candidate_id"] for r in kept] == ["i1__0", "i1__2"]
    assert stats == {"total_in": 4, "dropped_label": 1, "dropped_nms_dup": 1, "kept": 2}


def test_compute_pose_priors_from_gt_laplace(tmp_path: Path, monkeypatch):
    assets = tmp_path / "demo" / "assets"
    (assets / "hru" / "02_h_scenes").mkdir(parents=True)
    (assets / "hru_origin" / "02_h_scenes").mkdir(parents=True)
    # 509 changed -> positive, 510 unchanged -> negative
    Image.new("RGB", (8, 8), (10, 10, 10)).save(assets / "hru_origin" / "02_h_scenes" / "hru_509_a.webp", "WEBP")
    Image.new("RGB", (8, 8), (200, 200, 200)).save(assets / "hru" / "02_h_scenes" / "hru_509_a.webp", "WEBP")
    same = Image.new("RGB", (8, 8), (50, 50, 50))
    same.save(assets / "hru_origin" / "02_h_scenes" / "hru_510_b.webp", "WEBP")
    same.save(assets / "hru" / "02_h_scenes" / "hru_510_b.webp", "WEBP")

    monkeypatch.setattr(ve, "PROJECTS_DIR", tmp_path)
    priors = ve.compute_pose_priors_from_gt(roster="demo", gt_chars=("hru",))
    assert priors["total_images"] == 2 and priors["positive_images"] == 1
    assert np.isclose(priors["by_code"]["509"], 2.0 / 3.0)
    assert np.isclose(priors["by_code"]["510"], 1.0 / 3.0)
    assert np.isclose(priors["global"], 0.5)


def test_loco_fused_and_metrics_and_shuffle_null():
    rng = np.random.default_rng(42)
    n_per_char = 24
    chars = np.repeat(["c1", "c2", "c3", "c4"], n_per_char)
    y = np.tile(np.array([0] * 12 + [1] * 12), 4)
    emb = rng.normal(0, 1, size=(len(y), 32))
    emb[y == 1, :4] += 2.0
    sig = rng.normal(0, 1, size=(len(y), 4))
    sig[y == 1, 0] += 1.5

    p = ve.loco_predict_fused(sig, emb, y, chars, k=8)
    assert np.all(np.isfinite(p))
    assert ve.compute_pr_auc(p, y) > 0.90

    y_shuf = rng.permutation(y)
    p_shuf = ve.loco_predict_fused(sig, emb, y_shuf, chars, k=8)
    assert ve.compute_pr_auc(p_shuf, y_shuf) < 0.70

    hi, lo = ve.cost_thresholds(5, 20, 1)
    assert np.isclose(hi, 0.80) and np.isclose(lo, 0.05)
    dec = ve.triage(p, hi, lo)
    rep = ve.report_decisions(y, dec)
    assert rep["n"] == len(y) and rep["fp"] <= 2

    paired = ve.paired_vs_baseline(y, np.ones(len(y), dtype=bool), dec == "accept")
    assert paired["removed"] >= 40 and paired["added"] == 0 and paired["p"] < 0.001
