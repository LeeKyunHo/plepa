"""
plepa_engine.censor.verifier_runtime
M5A(신호 8개 + 포즈 사전확률 + 얼린 DINOv2-small 마스크 풀링) 검증기 번들의 학습·저장·지연 로드 및
라이브 판정에 영향을 주지 않는 그림자 기록(Shadow Mode) 런타임 모듈.
"""

from __future__ import annotations

from datetime import datetime
import gc
import json
import os
from pathlib import Path
import pickle
import threading
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple, Union

import cv2
import numpy as np
from PIL import Image
from sklearn.model_selection import LeaveOneGroupOut, cross_val_predict

from plepa_engine.config import ROOT_DIR
from ._runtime import logger
from .geometry import _box_iomin, _box_iou
from .hybrid_gates import _bbox_skin_ratio, _passes_case_a_rescue
from .ledger_crops import compute_square_crop_box
from .models import get_censor_device, _render_seg_items_mask
from .verifier_eval import (
    _embed_pipe,
    _logit,
    _meta_pipe,
    compute_pose_priors_from_gt,
    extract_signal_matrix,
    filter_unique_eval_rows,
    mask_pool,
    triage,
)

DEFAULT_VERIFIER_MODEL_PATH = ROOT_DIR / "models" / "censor_verifier_dinov2.pkl"
DEFAULT_SHADOW_LOG_PATH = ROOT_DIR / "agent_runs" / "censor_shadow_log.jsonl"
DINOV2_MODEL_ID = "facebook/dinov2-small"
VERIFIER_VERSION = "m5a_dinov2_v1"

_ENV_SHADOW_ENABLED = "PLEPA_CENSOR_SHADOW_VERIFIER"
_ENV_SHADOW_LOG_PATH = "PLEPA_CENSOR_SHADOW_LOG_PATH"
_ENV_VERIFIER_PATH = "PLEPA_CENSOR_VERIFIER_MODEL"
_FALSY_VALUES = frozenset({"0", "false", "off", "no"})

_BUNDLE_LOCK = threading.Lock()
_BUNDLE_CACHE: Dict[str, Any] = {"path": None, "bundle": None}
_DINO_LOCK = threading.Lock()
_DINO_CACHE: Dict[str, Any] = {"model_id": None, "extractor": None}


def is_shadow_verifier_enabled(override: Optional[bool] = None) -> bool:
    """그림자 검증기 기록 여부를 반환합니다. pytest 중에는 환경변수 미지정 시 False입니다."""
    if override is not None:
        return bool(override)
    raw = os.environ.get(_ENV_SHADOW_ENABLED)
    if raw is not None and raw.strip():
        return raw.strip().lower() not in _FALSY_VALUES
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return False
    return True


def train_and_save_m5a_bundle(
    ledger_dir: Union[str, Path],
    out_model_path: Union[str, Path] = DEFAULT_VERIFIER_MODEL_PATH,
    *,
    roster: str = "trio_love",
    gt_chars: Sequence[str] = ("hru", "lna", "mna"),
    k: int = 16,
    c_emb: float = 0.1,
    c_meta: float = 0.3,
    accept_thr: float = 0.80,
    reject_thr: float = 0.05,
    pose_priors: Optional[Dict[str, Any]] = None,
    features_npz_name: str = "features_dinov2.npz",
) -> Dict[str, Any]:
    """후보 장부와 DINOv2 캐시 특징으로 M5A 번들을 누수 없이 학습·저장합니다."""
    from .candidate_ledger import load_ledger

    ld = Path(ledger_dir)
    rows, filter_stats = filter_unique_eval_rows(load_ledger(ld / "candidates.jsonl"))
    npz = np.load(ld / features_npz_name, allow_pickle=False)
    feat_map = {str(cid): feat for cid, feat in zip(npz["ids"], npz["feats"])}
    missing = [r["candidate_id"] for r in rows if r["candidate_id"] not in feat_map]
    if missing:
        raise ValueError(f"특징 캐시에 누락된 후보가 있습니다 ({len(missing)}건): {missing[:3]}")

    emb = np.stack([feat_map[r["candidate_id"]] for r in rows], axis=0).astype(np.float32)
    y = np.array([int(r["label"]) for r in rows], dtype=int)
    groups = np.array([str(r["character"]) for r in rows])
    priors = pose_priors if pose_priors is not None else compute_pose_priors_from_gt(roster, gt_chars)
    _, X_prior = extract_signal_matrix(rows, priors)

    uniq_groups, grp_counts = np.unique(groups, return_counts=True)
    if len(uniq_groups) >= 2:
        min_fold_n = len(y) - int(grp_counts.max())
        s_oof = cross_val_predict(
            _embed_pipe(min_fold_n, emb.shape[1], k, c_emb),
            emb, y, groups=groups, cv=LeaveOneGroupOut(), method="predict_proba",
        )[:, 1]
    else:
        s_oof = _embed_pipe(len(y), emb.shape[1], k, c_emb).fit(emb, y).predict_proba(emb)[:, 1]

    embed_model = _embed_pipe(len(y), emb.shape[1], k, c_emb).fit(emb, y)
    meta_model = _meta_pipe(c_meta).fit(np.c_[X_prior, _logit(s_oof)], y)

    bundle: Dict[str, Any] = {
        "version": VERIFIER_VERSION,
        "dinov2_model_id": DINOV2_MODEL_ID,
        "embed_model": embed_model,
        "meta_model": meta_model,
        "pose_priors": priors,
        "thresholds": {"accept": float(accept_thr), "reject": float(reject_thr)},
        "train_stats": {
            "filter_stats": filter_stats,
            "n_samples": int(len(y)),
            "pos": int((y == 1).sum()),
            "neg": int((y == 0).sum()),
            "chars": [str(c) for c in uniq_groups],
            "emb_dim": int(emb.shape[1]),
        },
        "trained_at": datetime.now().isoformat(timespec="seconds"),
    }
    out_p = Path(out_model_path)
    out_p.parent.mkdir(parents=True, exist_ok=True)
    tmp_p = out_p.with_suffix(out_p.suffix + ".tmp")
    with tmp_p.open("wb") as fh:
        pickle.dump(bundle, fh)
    os.replace(tmp_p, out_p)
    return bundle


def get_verifier_bundle(model_path: Optional[Path] = None) -> Optional[Dict[str, Any]]:
    """저장된 M5A 검증기 번들을 스레드 안전하게 지연 로드합니다."""
    env_p = os.environ.get(_ENV_VERIFIER_PATH, "").strip()
    target = Path(model_path) if model_path is not None else (Path(env_p) if env_p else DEFAULT_VERIFIER_MODEL_PATH)
    with _BUNDLE_LOCK:
        if _BUNDLE_CACHE["path"] == str(target) and _BUNDLE_CACHE["bundle"] is not None:
            return _BUNDLE_CACHE["bundle"]
        if not target.is_file():
            return None
        try:
            with target.open("rb") as fh:
                bundle = pickle.load(fh)
            _BUNDLE_CACHE.update({"path": str(target), "bundle": bundle})
            return bundle
        except Exception as exc:
            logger.debug(f"[ShadowVerifier] 번들 로드 실패: {exc}")
            return None


def get_dinov2_extractor(model_id: str = DINOV2_MODEL_ID) -> Optional[Tuple[Any, Any, int, str]]:
    """얼린 DINOv2-small 프로세서·모델을 스레드 안전하게 지연 로드합니다."""
    with _DINO_LOCK:
        if _DINO_CACHE["model_id"] == model_id and _DINO_CACHE["extractor"] is not None:
            return _DINO_CACHE["extractor"]
        try:
            import torch
            from transformers import AutoImageProcessor, AutoModel

            device = get_censor_device()
            if device == "cuda" and not torch.cuda.is_available():
                device = "cpu"
            processor = AutoImageProcessor.from_pretrained(model_id)
            model = AutoModel.from_pretrained(model_id).to(device).eval()
            n_reg = int(getattr(model.config, "num_register_tokens", 0))
            ext = (processor, model, n_reg, device)
            _DINO_CACHE.update({"model_id": model_id, "extractor": ext})
            return ext
        except Exception as exc:
            logger.debug(f"[ShadowVerifier] DINOv2 로드 실패: {exc}")
            return None


def unload_verifier_models() -> None:
    """그림자 검증기 번들 및 DINOv2 모델 캐시를 해제합니다."""
    with _BUNDLE_LOCK:
        _BUNDLE_CACHE.update({"path": None, "bundle": None})
    with _DINO_LOCK:
        _DINO_CACHE.update({"model_id": None, "extractor": None})
    gc.collect()
    try:
        import torch

        if torch.cuda.is_available():
            torch.cuda.empty_cache()
    except Exception:
        pass


def extract_single_dinov2_embedding(
    img_rgb: Image.Image,
    bbox: Sequence[int],
    mask_u8: Optional[np.ndarray],
    *,
    extractor: Optional[Any] = None,
) -> np.ndarray:
    """선 없는 원본 이미지에서 1.3×/3.0× 클린 크롭을 잘라 DINOv2 마스크 풀링 벡터를 반환합니다."""
    import torch

    ext = extractor if extractor is not None else get_dinov2_extractor()
    if ext is None:
        raise RuntimeError("DINOv2 추출기를 로드할 수 없습니다.")
    processor, model, n_reg, device = ext
    w, h = img_rgb.size
    crops: List[Image.Image] = []
    masks: List[np.ndarray] = []
    base_m = (mask_u8.astype(np.float32) / 255.0) if (mask_u8 is not None and mask_u8.size > 0) else None
    for scale, min_sz in ((1.3, 0), (3.0, 320)):
        rx1, ry1, rx2, ry2 = compute_square_crop_box(bbox, w, h, scale_factor=scale, min_size=min_sz)
        crops.append(img_rgb.crop((rx1, ry1, rx2, ry2)).convert("RGB"))
        if base_m is not None:
            masks.append(base_m[ry1:ry2, rx1:rx2])
        else:
            fallback = np.zeros((max(1, ry2 - ry1), max(1, rx2 - rx1)), dtype=np.float32)
            bx1, by1 = max(0, int(bbox[0]) - rx1), max(0, int(bbox[1]) - ry1)
            bx2, by2 = min(fallback.shape[1], max(bx1 + 1, int(bbox[2]) - rx1)), min(fallback.shape[0], max(by1 + 1, int(bbox[3]) - ry1))
            fallback[by1:by2, bx1:bx2] = 1.0
            masks.append(fallback)
    with torch.inference_mode():
        inputs = processor(images=crops, return_tensors="pt").to(device)
        out = model(**inputs).last_hidden_state[:, 1 + n_reg :, :].detach().cpu().numpy()
    side = int(round(out.shape[1] ** 0.5))
    pooled = [
        mask_pool(out[i].reshape(side, side, -1), cv2.resize(masks[i], (side, side), interpolation=cv2.INTER_AREA), 2)
        for i in range(2)
    ]
    return np.concatenate(pooled).astype(np.float32)


def score_candidate_shadow(
    img_rgb: Image.Image,
    row_meta: Dict[str, Any],
    mask_u8: Optional[np.ndarray],
    *,
    bundle: Optional[Dict[str, Any]] = None,
    extractor: Optional[Any] = None,
    embedding: Optional[np.ndarray] = None,
) -> Optional[Dict[str, Any]]:
    """단일 후보에 대한 M5A 확률(`p_emb`, `p_fused`)과 3갈래 판정(`triage`)을 반환합니다."""
    try:
        from .candidate_ledger import _best_deep_match

        b = bundle if bundle is not None else get_verifier_bundle()
        if b is None:
            return None
        emb_vec = embedding if embedding is not None else extract_single_dinov2_embedding(
            img_rgb, row_meta["bbox"], mask_u8, extractor=extractor,
        )
        p_emb = float(b["embed_model"].predict_proba(emb_vec.reshape(1, -1))[0, 1])
        _, X_prior = extract_signal_matrix([row_meta], b.get("pose_priors"))
        p_fused = float(b["meta_model"].predict_proba(np.c_[X_prior, _logit(p_emb)])[0, 1])
        th = b.get("thresholds") or {"accept": 0.80, "reject": 0.05}
        dec = str(triage(np.array([p_fused]), float(th["accept"]), float(th["reject"]))[0])
        return {
            "p_emb": round(p_emb, 5),
            "p_fused": round(p_fused, 5),
            "triage": dec,
            "version": str(b.get("version") or VERIFIER_VERSION),
        }
    except Exception as exc:
        logger.debug(f"[ShadowVerifier] 후보 채점 예외(무시): {exc}")
        return None


def maybe_log_shadow_decisions(
    img_rgb: Image.Image,
    seg_items: Sequence[Tuple[Tuple[int, int, int, int], str, float, np.ndarray]],
    deep_cands: Sequence[Tuple[Tuple[int, int, int, int], str, float]],
    eff_skin: np.ndarray,
    *,
    pose_code: Any = None,
    pose_cat: Optional[str] = None,
    roster: Optional[str] = None,
    fastpath_conf: float = 0.92,
    shadow_override: Optional[bool] = None,
    log_path: Union[str, Path, None] = None,
    bundle: Optional[Dict[str, Any]] = None,
    extractor: Optional[Any] = None,
) -> List[Dict[str, Any]]:
    """그림자 모드 활성 시 모든 `seg_items` 후보를 M5A로 채점해 JSONL에만 기록합니다."""
    if not seg_items or not is_shadow_verifier_enabled(shadow_override):
        return []
    try:
        from .candidate_ledger import _best_deep_match

        b = bundle if bundle is not None else get_verifier_bundle()
        if b is None:
            return []
        w, h = img_rgb.size
        has_fastpath = any(float(it[2]) >= fastpath_conf for it in seg_items)
        env_log = os.environ.get(_ENV_SHADOW_LOG_PATH, "").strip()
        target_log = Path(log_path) if log_path is not None else (Path(env_log) if env_log else DEFAULT_SHADOW_LOG_PATH)
        logged: List[Dict[str, Any]] = []
        for it in seg_items:
            bx, lbl, sc, _ = it
            iou_ab, iomin_ab, conf_a = _best_deep_match(bx, deep_cands)
            if has_fastpath and float(sc) >= 0.25:
                route = "fastpath"
            elif deep_cands and (iou_ab >= 0.15 or iomin_ab >= 0.25):
                route = "ab_consensus"
            elif _passes_case_a_rescue(it, bool(deep_cands), eff_skin, h):
                route = "caseA_secondary" if deep_cands else "caseA_solo"
            else:
                route = "below_caseA"
            bx1, by1, bx2, by2 = [int(v) for v in bx]
            row_meta = {
                "bbox": [bx1, by1, bx2, by2], "conf_b": float(sc), "conf_a": conf_a,
                "iou_ab": iou_ab, "iomin_ab": iomin_ab,
                "area_ratio": float(max(0, bx2 - bx1) * max(0, by2 - by1)) / float(max(1, w * h)),
                "skin_ratio": _bbox_skin_ratio(eff_skin, bx, w, h),
                "edge_dist": float(min(bx1, by1, w - bx2, h - by2)) / float(max(1, min(w, h))),
                "pose_code": None if pose_code is None else str(pose_code), "pose_cat": pose_cat,
            }
            mask_u8 = _render_seg_items_mask(w, h, [it])
            scored = score_candidate_shadow(img_rgb, row_meta, mask_u8, bundle=b, extractor=extractor)
            if scored is None:
                continue
            entry = {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "route": route, "label": str(lbl), "roster": roster,
                **row_meta, **scored,
            }
            logged.append(entry)
        if logged:
            target_log.parent.mkdir(parents=True, exist_ok=True)
            with target_log.open("a", encoding="utf-8") as fh:
                fh.writelines(json.dumps(e, ensure_ascii=False) + "\n" for e in logged)
        return logged
    except Exception as exc:
        logger.debug(f"[ShadowVerifier] 그림자 로그 예외(무시): {exc}")
        return []
