"""
plepa_engine.censor.verifier_eval
후보 검증기 2단계 비교 실험용 마스크 풀링, 중복 제거, 사전확률 집계,
캐릭터 단위 교차검증(LOCO) 융합 모델 및 비용 기준 3갈래 판정 지표 모듈.
"""

from __future__ import annotations

from collections import defaultdict
import hashlib
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple
import warnings

import numpy as np
from scipy.stats import beta, binomtest
from sklearn.decomposition import PCA
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score
from sklearn.model_selection import LeaveOneGroupOut, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

from plepa_engine.config import PROJECTS_DIR
from .geometry import _box_iomin, _box_iou
from .policy import get_pose_category

warnings.filterwarnings("ignore", message=".*'C' was deprecated.*")

_CODE_RE = re.compile(r"^[a-z0-9]+_([A-Za-z]\d{2,3}|\d{3})(?:_|\.)")


def _logit(p: np.ndarray | float) -> np.ndarray:
    arr = np.clip(np.asarray(p, dtype=np.float64), 1e-4, 1.0 - 1e-4)
    return np.log(arr / (1.0 - arr))


def mask_pool(grid: np.ndarray, mask: np.ndarray, ring: int = 2) -> np.ndarray:
    """패치 특징 격자 `(H, W, D)`에서 마스크 안쪽·바깥 고리 평균과 차이를 이어 `3*D` 벡터로 반환합니다."""
    g = np.asarray(grid, dtype=np.float64)
    inner = np.clip(np.asarray(mask, dtype=np.float64), 0.0, 1.0)
    if inner.sum() < 1e-6:
        # 리사이즈 후 소실된 극소 마스크는 최댓값(또는 중앙) 1셀로 안전 폴백
        flat_idx = int(np.argmax(inner)) if inner.max() > 0 else (inner.shape[0] // 2) * inner.shape[1] + (inner.shape[1] // 2)
        inner = np.zeros_like(inner)
        inner.flat[flat_idx] = 1.0
    grown = inner > 0
    for _ in range(max(1, int(ring))):
        p = np.pad(grown, 1)
        grown = p[1:-1, 1:-1] | p[:-2, 1:-1] | p[2:, 1:-1] | p[1:-1, :-2] | p[1:-1, 2:]
    outer = (grown & (inner == 0)).astype(np.float64)
    if outer.sum() < 1e-6:
        outer = (inner == 0).astype(np.float64)
    a = (g * inner[..., None]).sum((0, 1)) / max(float(inner.sum()), 1e-6)
    b = (g * outer[..., None]).sum((0, 1)) / max(float(outer.sum()), 1e-6)
    return np.concatenate([a, b, a - b]).astype(np.float32)


def filter_unique_eval_rows(rows: Sequence[Dict[str, Any]]) -> Tuple[List[Dict[str, Any]], Dict[str, int]]:
    """애매(`-1`/미라벨)와 상위 활성 후보와 겹치는 `prefilter_drop` 중복(`nms_dup`)을 제외합니다."""
    by_img: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_img[str(r.get("image_id") or "")].append(r)

    kept: List[Dict[str, Any]] = []
    stats = {"total_in": len(rows), "dropped_label": 0, "dropped_nms_dup": 0, "kept": 0}
    for items in by_img.values():
        active = [r for r in items if bool(r.get("would_pass_models_prefilter"))]
        for r in items:
            if r.get("label") not in (0, 1):
                stats["dropped_label"] += 1
                continue
            if r.get("route") == "prefilter_drop" and active:
                rbox = tuple(int(v) for v in r["bbox"])
                if any(
                    _box_iou(rbox, tuple(int(v) for v in o["bbox"])) >= 0.35
                    or _box_iomin(rbox, tuple(int(v) for v in o["bbox"])) >= 0.55
                    for o in active
                ):
                    stats["dropped_nms_dup"] += 1
                    continue
            kept.append(r)
    kept.sort(key=lambda r: (str(r.get("character") or ""), str(r.get("image_id") or ""), str(r.get("candidate_id") or "")))
    stats["kept"] = len(kept)
    return kept, stats


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def compute_pose_priors_from_gt(
    roster: str = "trio_love",
    gt_chars: Sequence[str] = ("hru", "lna", "mna"),
) -> Dict[str, Any]:
    """학습 전용 정답 캐릭터(`hru`, `lna`, `mna`)의 live/origin 차이로 라플라스 스무딩 사전확률을 계산합니다."""
    assets_root = PROJECTS_DIR / roster / "assets"
    by_code: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    by_cat: Dict[str, List[int]] = defaultdict(lambda: [0, 0])
    g_pos = g_tot = 0

    for ch in gt_chars:
        origin_dir = assets_root / f"{ch}_origin"
        live_dir = assets_root / ch
        if not origin_dir.is_dir() or not live_dir.is_dir():
            continue
        for orig_p in sorted(origin_dir.rglob("*.webp")):
            live_p = live_dir / orig_p.relative_to(origin_dir)
            if not live_p.is_file():
                continue
            is_pos = 1 if (_sha256_file(live_p) != _sha256_file(orig_p)) else 0
            g_pos += is_pos
            g_tot += 1
            m = _CODE_RE.match(orig_p.name)
            if not m:
                continue
            code = m.group(1).upper()
            by_code[code][0] += is_pos
            by_code[code][1] += 1
            cat = get_pose_category(code, roster=roster) or "unknown"
            by_cat[cat][0] += is_pos
            by_cat[cat][1] += 1

    smooth = lambda p, n: round((p + 1.0) / (n + 2.0), 6)
    return {
        "gt_chars": list(gt_chars),
        "total_images": g_tot,
        "positive_images": g_pos,
        "global": smooth(g_pos, g_tot),
        "by_code": {k: smooth(v[0], v[1]) for k, v in sorted(by_code.items())},
        "by_cat": {k: smooth(v[0], v[1]) for k, v in sorted(by_cat.items())},
    }


def lookup_pose_prior(row: Dict[str, Any], pose_priors: Dict[str, Any]) -> float:
    code = str(row.get("pose_code") or "").upper()
    cat = str(row.get("pose_cat") or "unknown")
    by_code = pose_priors.get("by_code") or {}
    if code and code in by_code:
        return float(by_code[code])
    by_cat = pose_priors.get("by_cat") or {}
    if cat in by_cat:
        return float(by_cat[cat])
    return float(pose_priors.get("global", 0.5))


def extract_signal_matrix(
    rows: Sequence[Dict[str, Any]],
    pose_priors: Optional[Dict[str, Any]] = None,
) -> Tuple[np.ndarray, np.ndarray]:
    """기존 신호 8개(`X_base`)와 사전확률 포함 9개(`X_with_prior`) 특징 행렬을 생성합니다."""
    base_list: List[List[float]] = []
    prior_list: List[List[float]] = []
    for r in rows:
        conf_b = float(r.get("conf_b") or 0.0)
        conf_a_raw = r.get("conf_a")
        has_a = 1.0 if conf_a_raw is not None else 0.0
        conf_a_val = float(conf_a_raw) if conf_a_raw is not None else 0.0
        area_log = math.log1p(max(0.0, float(r.get("area_ratio") or 0.0)) * 1000.0)
        feats = [
            float(_logit(conf_b)),
            has_a,
            conf_a_val,
            float(r.get("iou_ab") or 0.0),
            float(r.get("iomin_ab") or 0.0),
            area_log,
            float(r.get("skin_ratio") or 0.0),
            float(r.get("edge_dist") or 0.0),
        ]
        base_list.append(feats)
        pi = lookup_pose_prior(r, pose_priors) if pose_priors else 0.5
        prior_list.append(feats + [float(_logit(pi))])
    return np.asarray(base_list, dtype=np.float64), np.asarray(prior_list, dtype=np.float64)


def _embed_pipe(n_samples: int, n_features: int, k: int, c_emb: float):
    eff_k = max(1, min(int(k), max(1, n_samples - 2), max(1, n_features)))
    return make_pipeline(StandardScaler(), PCA(eff_k, random_state=0), LogisticRegression(C=c_emb, max_iter=2000))


def _meta_pipe(c_meta: float):
    return make_pipeline(StandardScaler(), LogisticRegression(C=c_meta, max_iter=2000))


def loco_predict_signals(X: np.ndarray, y: np.ndarray, groups: np.ndarray, C: float = 0.3) -> np.ndarray:
    """캐릭터 하나를 통째로 빼고 신호 기반 로지스틱 회귀로 예측 확률을 계산합니다."""
    out = np.full(len(y), np.nan, dtype=np.float64)
    for tr, te in LeaveOneGroupOut().split(X, y, groups):
        model = _meta_pipe(C).fit(X[tr], y[tr])
        out[te] = model.predict_proba(X[te])[:, 1]
    return out


def loco_predict_fused(
    signals: np.ndarray,
    emb: np.ndarray,
    y: np.ndarray,
    groups: np.ndarray,
    k: int = 16,
    c_emb: float = 0.1,
    c_meta: float = 0.3,
) -> np.ndarray:
    """2단 LOCO 융합: 바깥 폴드 안에서 안쪽 OOF 임베딩 점수를 만들어 메타 모델에 투입합니다."""
    out = np.full(len(y), np.nan, dtype=np.float64)
    for tr, te in LeaveOneGroupOut().split(signals, y, groups):
        n_tr_groups = len(np.unique(groups[tr]))
        min_fold_n = len(tr) - int(max(np.unique(groups[tr], return_counts=True)[1]))
        inner_model = _embed_pipe(min_fold_n, emb.shape[1], k, c_emb)
        if n_tr_groups >= 2:
            s_tr = cross_val_predict(
                inner_model, emb[tr], y[tr], groups=groups[tr], cv=LeaveOneGroupOut(), method="predict_proba",
            )[:, 1]
        else:
            s_tr = inner_model.fit(emb[tr], y[tr]).predict_proba(emb[tr])[:, 1]
        full_emb_model = _embed_pipe(len(tr), emb.shape[1], k, c_emb).fit(emb[tr], y[tr])
        s_te = full_emb_model.predict_proba(emb[te])[:, 1]
        meta = _meta_pipe(c_meta).fit(np.c_[signals[tr], _logit(s_tr)], y[tr])
        out[te] = meta.predict_proba(np.c_[signals[te], _logit(s_te)])[:, 1]
    return out


def cost_thresholds(c_fp: float = 5.0, c_fn: float = 20.0, c_review: float = 1.0) -> Tuple[float, float]:
    """비용 기반 자동 확정·기각 문턱 `(hi, lo)`를 계산합니다."""
    hi, lo = 1.0 - float(c_review) / float(c_fp), float(c_review) / float(c_fn)
    if hi <= lo:
        hi = lo = float(c_fp) / float(c_fp + c_fn)
    return hi, lo


def triage(p: np.ndarray, hi: float, lo: float) -> np.ndarray:
    arr = np.asarray(p, dtype=np.float64)
    return np.where(arr >= hi, "accept", np.where(arr < lo, "reject", "review"))


def upper_clopper_pearson(k: int, n: int, d: float = 0.05) -> float:
    return 1.0 if n == 0 or k >= n else float(beta.ppf(1.0 - d, k + 1, n - k))


def report_decisions(y: np.ndarray, decision: np.ndarray) -> Dict[str, Any]:
    y_arr = np.asarray(y, dtype=int)
    dec = np.asarray(decision)
    a, r = dec == "accept", dec == "reject"
    fp, fn = int((y_arr[a] == 0).sum()), int((y_arr[r] == 1).sum())
    n_pos = max(int((y_arr == 1).sum()), 1)
    return {
        "n": int(len(y_arr)),
        "accept": int(a.sum()),
        "fp": fp,
        "fp_upper95": round(upper_clopper_pearson(fp, int(a.sum())), 3),
        "reject": int(r.sum()),
        "lost": fn,
        "lost_rate": round(float(fn) / float(n_pos), 3),
        "review": int((dec == "review").sum()),
        "review_rate": round(float((dec == "review").mean()), 3) if len(y_arr) else 0.0,
    }


def paired_vs_baseline(y: np.ndarray, old_accept: np.ndarray, new_accept: np.ndarray) -> Dict[str, Any]:
    y_arr = np.asarray(y, dtype=int)
    old_a, new_a = np.asarray(old_accept, dtype=bool), np.asarray(new_accept, dtype=bool)
    neg, pos = y_arr == 0, y_arr == 1
    gone = int((neg & old_a & ~new_a).sum())
    born = int((neg & ~old_a & new_a).sum())
    pval = float(binomtest(gone, gone + born).pvalue) if (gone + born) > 0 else 1.0
    n_pos = max(int(pos.sum()), 1)
    return {
        "removed": gone,
        "added": born,
        "p": round(pval, 4),
        "recall_old": round(float((pos & old_a).sum()) / float(n_pos), 4),
        "recall_new": round(float((pos & new_a).sum()) / float(n_pos), 4),
    }


def threshold_at_recall(p: np.ndarray, y: np.ndarray, recall: float = 0.95) -> float:
    pos = np.sort(np.asarray(p, dtype=np.float64)[np.asarray(y, dtype=int) == 1])
    if len(pos) == 0:
        return 1.0
    idx = max(0, min(len(pos) - 1, int(math.floor((1.0 - recall) * len(pos)))))
    return float(pos[idx])


def compute_pr_auc(p: np.ndarray, y: np.ndarray) -> float:
    y_arr = np.asarray(y, dtype=int)
    if len(np.unique(y_arr)) < 2:
        return 0.0
    return round(float(average_precision_score(y_arr, np.asarray(p, dtype=np.float64))), 4)


def compute_augrc(p: np.ndarray, y: np.ndarray) -> float:
    """일반화된 위험-커버리지 곡선 면적(AUGRC, 낮을수록 우수)."""
    order = np.argsort(-np.asarray(p, dtype=np.float64))
    y_sorted = np.asarray(y, dtype=int)[order]
    n = len(y_sorted)
    if n == 0:
        return 0.0
    cum_err = np.cumsum(y_sorted == 0)
    # 각 커버리지 k/n에서 전체 표본 대비 오탐 비율 (risk * coverage = cum_err / n)
    return round(float(np.mean(cum_err / float(n))), 4)
