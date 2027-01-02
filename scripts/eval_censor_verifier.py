"""
scripts/eval_censor_verifier.py
라벨링 완료된 후보 장부(candidates.jsonl)에서 5가지 판정 방식(M0~M5B)을
캐릭터 단위 교차검증(LOCO)으로 공정 비교해 eval_5methods_report.json을 생성합니다.
크롭은 반드시 선이 없는 원본 이미지에서 추출합니다.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from plepa_engine.censor.candidate_ledger import load_ledger
from plepa_engine.censor.ledger_crops import compute_square_crop_box
from plepa_engine.censor.verifier_eval import (
    compute_augrc,
    compute_pose_priors_from_gt,
    compute_pr_auc,
    cost_thresholds,
    extract_signal_matrix,
    filter_unique_eval_rows,
    loco_predict_fused,
    loco_predict_signals,
    mask_pool,
    paired_vs_baseline,
    report_decisions,
    threshold_at_recall,
    triage,
)

DEFAULT_LEDGER_DIR = ROOT_DIR / "agent_runs" / "20270102_censor_ledger"
DINOV2_ID = "facebook/dinov2-small"
WD_REPO_DIRNAME = "models--SmilingWolf--wd-swinv2-tagger-v3"


def _clean_crop_and_mask(row: Dict[str, Any], ledger_dir: Path, scale: float, min_size: int) -> Tuple[Image.Image, np.ndarray]:
    with Image.open(row["image_path"]) as opened:
        img_rgb = opened.convert("RGB")
    w, h = img_rgb.size
    rx1, ry1, rx2, ry2 = compute_square_crop_box(row["bbox"], w, h, scale_factor=scale, min_size=min_size)
    crop_img = img_rgb.crop((rx1, ry1, rx2, ry2))
    m_path = ledger_dir / row["mask_path"]
    with Image.open(m_path) as m_open:
        m_full = np.asarray(m_open.convert("L"), dtype=np.float32) / 255.0
    return crop_img, m_full[ry1:ry2, rx1:rx2]


def _extract_dinov2_features(rows: Sequence[Dict[str, Any]], ledger_dir: Path, cache_path: Path, device: str) -> Optional[np.ndarray]:
    if cache_path.is_file():
        data = np.load(cache_path, allow_pickle=False)
        if list(data["ids"]) == [r["candidate_id"] for r in rows]:
            print(f"[DINOv2] 캐시 로드: {cache_path} shape={data['feats'].shape}")
            return data["feats"]
    try:
        import torch
        from transformers import AutoImageProcessor, AutoModel

        print(f"[DINOv2] 모델 로드 시도: {DINOV2_ID} ({device})")
        processor = AutoImageProcessor.from_pretrained(DINOV2_ID)
        model = AutoModel.from_pretrained(DINOV2_ID).to(device).eval()
        n_reg = int(getattr(model.config, "num_register_tokens", 0))
        feats_list: List[np.ndarray] = []
        t0 = time.time()
        with torch.inference_mode():
            for i, row in enumerate(rows, start=1):
                c13, m13 = _clean_crop_and_mask(row, ledger_dir, 1.3, 0)
                c30, m30 = _clean_crop_and_mask(row, ledger_dir, 3.0, 320)
                inputs = processor(images=[c13, c30], return_tensors="pt").to(device)
                out = model(**inputs).last_hidden_state[:, 1 + n_reg :, :].detach().cpu().numpy()
                n_patches = out.shape[1]
                side = int(round(n_patches ** 0.5))
                if side * side != n_patches:
                    raise RuntimeError(f"비정사각형 패치 수: {n_patches}")
                g13 = out[0].reshape(side, side, -1)
                g30 = out[1].reshape(side, side, -1)
                m13_r = cv2.resize(m13, (side, side), interpolation=cv2.INTER_AREA)
                m30_r = cv2.resize(m30, (side, side), interpolation=cv2.INTER_AREA)
                feats_list.append(np.concatenate([mask_pool(g13, m13_r, 2), mask_pool(g30, m30_r, 2)]))
                if i % 80 == 0 or i == len(rows):
                    print(f"  [DINOv2] {i}/{len(rows)} ({time.time() - t0:.1f}s)", flush=True)
        feats = np.stack(feats_list, axis=0).astype(np.float32)
        np.savez_compressed(cache_path, ids=np.array([r["candidate_id"] for r in rows]), feats=feats)
        del model
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
        return feats
    except Exception as exc:
        print(f"[DINOv2][SKIP] 추출 실패: {exc}")
        return None


def _find_wd_onnx_path() -> Optional[Path]:
    hub = Path.home() / ".cache" / "huggingface" / "hub" / WD_REPO_DIRNAME / "snapshots"
    if not hub.is_dir():
        return None
    matches = sorted(hub.rglob("model.onnx"))
    return matches[-1] if matches else None


def _wd_preprocess(crop_img: Image.Image, target: int = 448) -> np.ndarray:
    canvas = Image.new("RGB", (max(crop_img.size), max(crop_img.size)), (255, 255, 255))
    ox = (canvas.width - crop_img.width) // 2
    oy = (canvas.height - crop_img.height) // 2
    canvas.paste(crop_img, (ox, oy))
    resized = canvas.resize((target, target), Image.BICUBIC)
    arr = np.asarray(resized, dtype=np.float32)[:, :, ::-1]  # RGB -> BGR
    return arr


def _extract_wd_features(rows: Sequence[Dict[str, Any]], ledger_dir: Path, cache_path: Path) -> Optional[np.ndarray]:
    if cache_path.is_file():
        data = np.load(cache_path, allow_pickle=False)
        if list(data["ids"]) == [r["candidate_id"] for r in rows]:
            print(f"[WD-SwinV2] 캐시 로드: {cache_path} shape={data['feats'].shape}")
            return data["feats"]
    onnx_path = _find_wd_onnx_path()
    if onnx_path is None:
        print("[WD-SwinV2][SKIP] 로컬 캐시에서 model.onnx를 찾지 못했습니다.")
        return None
    try:
        import onnxruntime as ort

        avail = ort.get_available_providers()
        provs = ["CUDAExecutionProvider", "CPUExecutionProvider"] if "CUDAExecutionProvider" in avail else ["CPUExecutionProvider"]
        sess = ort.InferenceSession(str(onnx_path), providers=provs)
        inp_name = sess.get_inputs()[0].name
        inp_shape = sess.get_inputs()[0].shape
        size = int(inp_shape[1]) if (len(inp_shape) >= 3 and isinstance(inp_shape[1], int)) else 448
        print(f"[WD-SwinV2] 로드 완료: {onnx_path.name} providers={sess.get_providers()} size={size}")
        feats_list: List[np.ndarray] = []
        t0 = time.time()
        for i, row in enumerate(rows, start=1):
            c13, _ = _clean_crop_and_mask(row, ledger_dir, 1.3, 0)
            c30, _ = _clean_crop_and_mask(row, ledger_dir, 3.0, 320)
            batch = np.stack([_wd_preprocess(c13, size), _wd_preprocess(c30, size)], axis=0)
            probs = sess.run(None, {inp_name: batch})[0]
            feats_list.append(np.concatenate([probs[0], probs[1]]).astype(np.float32))
            if i % 80 == 0 or i == len(rows):
                print(f"  [WD-SwinV2] {i}/{len(rows)} ({time.time() - t0:.1f}s)", flush=True)
        feats = np.stack(feats_list, axis=0).astype(np.float32)
        np.savez_compressed(cache_path, ids=np.array([r["candidate_id"] for r in rows]), feats=feats)
        return feats
    except Exception as exc:
        print(f"[WD-SwinV2][SKIP] 추출 실패: {exc}")
        return None


def _eval_one_method(
    name: str,
    y: np.ndarray,
    chars: np.ndarray,
    routes: np.ndarray,
    legacy_accept: np.ndarray,
    mid_mask: np.ndarray,
    probs: Optional[np.ndarray],
    fixed_decision: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    hi, lo = cost_thresholds(5.0, 20.0, 1.0)
    ca_mask = np.isin(routes, ["caseA_solo", "caseA_secondary"])
    if fixed_decision is not None:
        dec = fixed_decision
        accept_r95 = dec == "accept"
        res: Dict[str, Any] = {"mode": "rule"}
    else:
        assert probs is not None
        dec = triage(probs, hi, lo)
        thr95 = threshold_at_recall(probs, y, 0.95)
        accept_r95 = probs >= thr95
        res = {
            "mode": "prob",
            "pr_auc_all": compute_pr_auc(probs, y),
            "pr_auc_mid": compute_pr_auc(probs[mid_mask], y[mid_mask]),
            "augrc": compute_augrc(probs, y),
            "thr_at_r95": round(thr95, 4),
            "fp_at_r95": int((y[accept_r95] == 0).sum()),
            "fp_at_r95_case_a": int((y[accept_r95 & ca_mask] == 0).sum()),
        }
    res["cost_5_20_1"] = report_decisions(y, dec)
    res["paired_vs_M1_at_cost"] = paired_vs_baseline(y, legacy_accept, dec == "accept")
    res["paired_vs_M1_at_r95"] = paired_vs_baseline(y, legacy_accept, accept_r95)
    res["case_a_only_cost"] = report_decisions(y[ca_mask], dec[ca_mask]) if ca_mask.any() else {}
    per_char: Dict[str, Any] = {}
    worst_fp, worst_lost, worst_char = -1, -1.0, ""
    for ch in sorted(np.unique(chars)):
        m = chars == ch
        rep = report_decisions(y[m], dec[m])
        per_char[str(ch)] = rep
        if (rep["lost_rate"], rep["fp"]) > (worst_lost, worst_fp):
            worst_lost, worst_fp, worst_char = rep["lost_rate"], rep["fp"], str(ch)
    res["worst_char"] = {"char": worst_char, **per_char.get(worst_char, {})}
    res["per_char"] = per_char
    return res


def main() -> int:
    parser = argparse.ArgumentParser(description="5가지 판정 방식(M0~M5B) LOCO 비교 평가")
    parser.add_argument("--ledger-dir", default=str(DEFAULT_LEDGER_DIR))
    parser.add_argument("--device", default="cuda", choices=("cuda", "cpu"))
    parser.add_argument("--skip-dinov2", action="store_true")
    parser.add_argument("--skip-wd", action="store_true")
    args = parser.parse_args()

    ledger_dir = Path(args.ledger_dir)
    raw_rows = load_ledger(ledger_dir / "candidates.jsonl")
    rows, filter_stats = filter_unique_eval_rows(raw_rows)
    y = np.array([int(r["label"]) for r in rows], dtype=int)
    chars = np.array([str(r["character"]) for r in rows])
    routes = np.array([str(r["route"]) for r in rows])
    conf_b = np.array([float(r["conf_b"]) for r in rows], dtype=np.float64)
    mid_mask = (conf_b >= 0.05) & (conf_b < 0.92)

    print(f"[Data] {filter_stats} | pos={int((y==1).sum())} neg={int((y==0).sum())}")
    priors = compute_pose_priors_from_gt("trio_love", ("hru", "lna", "mna"))
    print(f"[Priors] gt={priors['gt_chars']} total={priors['total_images']} pos={priors['positive_images']} global={priors['global']}")
    X_base, X_prior = extract_signal_matrix(rows, priors)

    m0_dec = np.where(np.isin(routes, ["fastpath", "ab_consensus"]), "accept", np.where(np.isin(routes, ["caseA_solo", "caseA_secondary"]), "review", "reject"))
    m1_dec = np.where(np.isin(routes, ["fastpath", "ab_consensus", "caseA_solo", "caseA_secondary"]), "accept", "reject")
    m2_dec = np.where(np.isin(routes, ["fastpath", "ab_consensus"]) | (np.isin(routes, ["caseA_solo", "caseA_secondary"]) & (conf_b >= 0.42)), "accept", "reject")
    legacy_acc = m1_dec == "accept"

    methods: Dict[str, Any] = {
        "M0_safe_no_caseA": _eval_one_method("M0", y, chars, routes, legacy_acc, mid_mask, None, m0_dec),
        "M1_legacy_rule": _eval_one_method("M1", y, chars, routes, legacy_acc, mid_mask, None, m1_dec),
        "M2_thresh_042": _eval_one_method("M2", y, chars, routes, legacy_acc, mid_mask, None, m2_dec),
        "M3_signals_lr": _eval_one_method("M3", y, chars, routes, legacy_acc, mid_mask, loco_predict_signals(X_base, y, chars, 0.3)),
        "M4_signals_prior": _eval_one_method("M4", y, chars, routes, legacy_acc, mid_mask, loco_predict_signals(X_prior, y, chars, 0.3)),
    }
    if not args.skip_dinov2:
        dino_feats = _extract_dinov2_features(rows, ledger_dir, ledger_dir / "features_dinov2.npz", args.device)
        if dino_feats is not None:
            methods["M5A_dinov2_fused"] = _eval_one_method("M5A", y, chars, routes, legacy_acc, mid_mask, loco_predict_fused(X_prior, dino_feats, y, chars))
    if not args.skip_wd:
        wd_feats = _extract_wd_features(rows, ledger_dir, ledger_dir / "features_wd.npz")
        if wd_feats is not None:
            methods["M5B_wd_fused"] = _eval_one_method("M5B", y, chars, routes, legacy_acc, mid_mask, loco_predict_fused(X_prior, wd_feats, y, chars))

    report = {
        "filter_stats": filter_stats,
        "pos": int((y == 1).sum()), "neg": int((y == 0).sum()),
        "case_a_counts": {"pos": int(((y == 1) & np.isin(routes, ["caseA_solo", "caseA_secondary"])).sum()),
                          "neg": int(((y == 0) & np.isin(routes, ["caseA_solo", "caseA_secondary"])).sum())},
        "pose_priors_summary": {"gt_chars": priors["gt_chars"], "total": priors["total_images"], "pos": priors["positive_images"], "global": priors["global"]},
        "methods": methods,
    }
    out_path = ledger_dir / "eval_5methods_report.json"
    out_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n=== 5-METHOD LOCO COMPARISON (cost 5:20:1 -> accept>=0.80, reject<0.05) ===")
    for k, m in methods.items():
        c = m["cost_5_20_1"]
        pm = m["paired_vs_M1_at_cost"]
        extra = f"PR_mid={m['pr_auc_mid']:.3f} AUGRC={m['augrc']:.4f} FP@R95={m['fp_at_r95']}" if m["mode"] == "prob" else "rule"
        print(f"  {k:<18} acc={c['accept']:3d} fp={c['fp']:2d} lost={c['lost']:2d} rev={c['review_rate']:.3f} | vsM1(-{pm['removed']}/+{pm['added']} p={pm['p']}) | {extra}")
    print(f"\n[Saved] {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
