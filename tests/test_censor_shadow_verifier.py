"""Tests for M5A verifier bundle training, shadow-mode logging, and fault isolation."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
from PIL import Image
import torch

import plepa_engine.censor as censor
from plepa_engine.censor import verifier_runtime as vr


class _FakeProcessor:
    def __call__(self, images, return_tensors="pt"):
        return SimpleNamespace(to=lambda device: {"pixel_values": torch.zeros((len(images), 3, 28, 28))})


class _FakeDinoModel:
    config = SimpleNamespace(num_register_tokens=0)

    def __call__(self, **kw):
        b = kw["pixel_values"].shape[0]
        # CLS (1) + 2x2 patches (4) = 5 tokens, dim 4
        return SimpleNamespace(last_hidden_state=torch.ones((b, 5, 4), dtype=torch.float32))


def _make_synthetic_ledger(tmp_path: Path):
    ld = tmp_path / "ledger"
    ld.mkdir()
    rng = np.random.default_rng(7)
    rows = []
    ids = []
    feats = []
    for ch in ("c1", "c2", "c3"):
        for idx in range(12):
            lbl = 1 if idx >= 6 else 0
            cid = f"{ch}_{idx:03d}__0"
            rows.append({
                "candidate_id": cid, "image_id": f"{ch}_{idx:03d}", "character": ch,
                "pose_code": "509", "pose_cat": "doggy", "route": "ab_consensus" if lbl else "caseA_solo",
                "would_pass_models_prefilter": True, "bbox": [100, 120, 200, 240],
                "conf_b": 0.72 if lbl else 0.25, "conf_a": 0.65 if lbl else None,
                "iou_ab": 0.6 if lbl else 0.0, "iomin_ab": 0.7 if lbl else 0.0,
                "area_ratio": 0.04, "skin_ratio": 0.6, "edge_dist": 0.2, "label": lbl,
            })
            v = rng.normal(0, 1, size=24).astype(np.float32)
            v[:4] += 2.5 if lbl else -2.5
            ids.append(cid)
            feats.append(v)
    (ld / "candidates.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    np.savez_compressed(ld / "features_dinov2.npz", ids=np.array(ids), feats=np.stack(feats))
    return ld


def test_train_and_reload_m5a_bundle(tmp_path: Path):
    ld = _make_synthetic_ledger(tmp_path)
    out = tmp_path / "models" / "verifier.pkl"
    fake_priors = {"gt_chars": ["hru"], "total_images": 10, "positive_images": 8, "global": 0.75, "by_code": {}, "by_cat": {}}
    bundle = vr.train_and_save_m5a_bundle(ld, out, k=4, pose_priors=fake_priors)
    assert out.is_file() and bundle["version"] == vr.VERIFIER_VERSION
    assert bundle["train_stats"]["n_samples"] == 36

    vr.unload_verifier_models()
    reloaded = vr.get_verifier_bundle(out)
    assert reloaded is not None and reloaded["version"] == vr.VERIFIER_VERSION

    row = {"bbox": [100, 120, 200, 240], "conf_b": 0.85, "conf_a": 0.75, "iou_ab": 0.7, "iomin_ab": 0.8,
           "area_ratio": 0.04, "skin_ratio": 0.6, "edge_dist": 0.2, "pose_code": "509", "pose_cat": "doggy"}
    pos_emb = np.full((24,), 2.5, dtype=np.float32)
    scored = vr.score_candidate_shadow(Image.new("RGB", (400, 400)), row, None, bundle=reloaded, embedding=pos_emb)
    assert scored is not None and scored["p_fused"] > 0.7 and scored["triage"] in ("accept", "review", "reject")


def test_shadow_mode_does_not_alter_hybrid_output_and_isolates_errors(tmp_path: Path, monkeypatch):
    ld = _make_synthetic_ledger(tmp_path)
    out = tmp_path / "models" / "verifier.pkl"
    fake_priors = {"gt_chars": ["hru"], "total_images": 10, "positive_images": 8, "global": 0.75, "by_code": {}, "by_cat": {}}
    bundle = vr.train_and_save_m5a_bundle(ld, out, k=4, pose_priors=fake_priors)
    # Use a matching 24-dim extractor mock for hybrid shadow test
    monkeypatch.setattr(vr, "get_verifier_bundle", lambda *a, **kw: bundle)
    monkeypatch.setattr(vr, "get_dinov2_extractor", lambda *a, **kw: (_FakeProcessor(), _FakeDinoModel(), 0, "cpu"))
    shadow_log = tmp_path / "shadow.jsonl"
    monkeypatch.setenv("PLEPA_CENSOR_SHADOW_LOG_PATH", str(shadow_log))
    monkeypatch.delenv("PLEPA_CENSOR_CASE_A_REVIEW_ONLY", raising=False)

    img = Image.new("RGB", (400, 600), (240, 195, 175))
    box = (120, 260, 220, 380)
    poly = np.array([[120, 260], [220, 260], [220, 380], [120, 380]], dtype=np.int32)
    monkeypatch.setattr(censor, "get_custom_censor_seg_model", lambda: object())
    monkeypatch.setattr(censor, "_detect_target_candidates", lambda *a, **kw: [])
    monkeypatch.setattr(censor, "_infer_custom_censor_seg_items", lambda *a, **kw: [(box, "penis", 0.32, poly)])

    # 1. Shadow OFF
    monkeypatch.setenv("PLEPA_CENSOR_SHADOW_VERIFIER", "0")
    sink_off = []
    res_off = censor._resolve_hybrid_targets_with_priors(img, review_sink=sink_off)
    assert res_off[0] == [] and len(sink_off) == 1 and not shadow_log.exists()

    # 2. Shadow ON with failing extractor: pipeline must NOT crash and output matches OFF
    monkeypatch.setenv("PLEPA_CENSOR_SHADOW_VERIFIER", "1")
    def _boom(*a, **kw):
        raise RuntimeError("simulated extractor failure")
    monkeypatch.setattr(vr, "extract_single_dinov2_embedding", _boom)
    sink_on = []
    res_on = censor._resolve_hybrid_targets_with_priors(img, review_sink=sink_on)
    assert res_on[0] == res_off[0] and len(sink_on) == 1 and not shadow_log.exists()

    # 3. Shadow ON with matching fake embedding logs p_fused & triage cleanly
    monkeypatch.setattr(vr, "extract_single_dinov2_embedding", lambda *a, **kw: np.zeros((24,), dtype=np.float32))
    sink_ok = []
    res_ok = censor._resolve_hybrid_targets_with_priors(img, review_sink=sink_ok)
    assert res_ok[0] == res_off[0] and len(sink_ok) == 1
    assert shadow_log.is_file()
    entries = [json.loads(ln) for ln in shadow_log.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert len(entries) == 1 and entries[0]["route"] == "caseA_solo"
    assert "p_fused" in entries[0] and entries[0]["triage"] in ("accept", "review", "reject")
    assert entries[0]["version"] == vr.VERIFIER_VERSION
