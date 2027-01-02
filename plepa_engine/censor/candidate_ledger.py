"""
plepa_engine.censor.candidate_ledger
탐지기 B(conf=0.05) 전체 후보와 탐지기 A 신호를 수집해 JSONL 장부·마스크·크롭으로 저장·갱신합니다.
기존 에셋 이미지는 절대 수정하거나 덮어쓰지 않습니다.
"""

from __future__ import annotations

from collections import Counter
import json
import os
from pathlib import Path
import re
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import uuid

import cv2
import numpy as np
from PIL import Image

from .detection import _detect_target_candidates
from .geometry import _box_iomin, _box_iou, _has_hand_between_boxes, get_skin_mask
from .hybrid import _detect_hands_boxes
from .hybrid_gates import _bbox_skin_ratio, _passes_case_a_rescue, _primary_rank
from .ledger_crops import save_candidate_crops
from .models import _CENSOR_SEG_LOCK, get_censor_device, get_custom_censor_seg_model
from .policy import get_pose_category

_FILE_META_RE = re.compile(r"^([a-z0-9]+)_([A-Za-z]\d{2,3}|\d{3})(?:_|\.)")


def _parse_image_meta(img_path: Path) -> Dict[str, Any]:
    stem = img_path.stem
    m = _FILE_META_RE.match(img_path.name)
    character = m.group(1) if m else img_path.parent.parent.name.removesuffix("_origin")
    pose_code = m.group(2).upper() if m else None
    is_trio = any(p in ("trio", "trio_origin") for p in img_path.parts)
    if is_trio:
        character = img_path.parent.name
    return {
        "image_id": stem,
        "character": character,
        "pose_code": pose_code,
        "people_expected": 3 if is_trio else 2,
        "targets_expected": 1,
    }


def _to_np(val: Any) -> Optional[np.ndarray]:
    if val is None:
        return None
    return val.cpu().numpy() if hasattr(val, "cpu") else np.asarray(val)


def infer_raw_detector_b_candidates(
    img_rgb: Image.Image,
    seg_model: Any,
    min_conf: float = 0.05,
    skin_np: Optional[np.ndarray] = None,
) -> List[Dict[str, Any]]:
    """사전필터 이전의 raw YOLO-seg 후보(conf >= min_conf)를 전수 수집하고 필터 통과 여부를 태깅합니다."""
    if seg_model is None:
        return []
    w, h = img_rgb.size
    eff_skin = skin_np if skin_np is not None else get_skin_mask(np.array(img_rgb, dtype=np.uint8))
    infer_kwargs: Dict[str, Any] = {"conf": float(min_conf), "verbose": False}
    if hasattr(seg_model, "overrides"):
        infer_kwargs.update({"imgsz": 1024, "retina_masks": True, "device": get_censor_device()})
    with _CENSOR_SEG_LOCK:
        results = seg_model(img_rgb, **infer_kwargs)
    if not results:
        return []
    res0 = results[0]
    res_masks, res_boxes = getattr(res0, "masks", None), getattr(res0, "boxes", None)
    names = getattr(res0, "names", None) or {}
    polys = getattr(res_masks, "xy", None) if res_masks is not None else None
    if polys is None or len(polys) == 0:
        return []

    xyxy_arr = _to_np(getattr(res_boxes, "xyxy", None)) if res_boxes is not None else None
    conf_arr = _to_np(getattr(res_boxes, "conf", None)) if res_boxes is not None else None
    cls_arr = _to_np(getattr(res_boxes, "cls", None)) if res_boxes is not None else None
    min_box_px = max(8, int(round(min(w, h) * 0.01)))
    max_poly_area = float(w * h) * 0.25

    raw_items: List[Dict[str, Any]] = []
    for idx, poly in enumerate(polys):
        poly_pts = np.round(np.asarray(poly, dtype=np.float32)).astype(np.int32)
        if poly_pts.ndim != 2 or len(poly_pts) < 3:
            continue
        b = xyxy_arr[idx] if (xyxy_arr is not None and idx < len(xyxy_arr)) else (
            poly_pts[:, 0].min(), poly_pts[:, 1].min(), poly_pts[:, 0].max(), poly_pts[:, 1].max()
        )
        bx1, by1 = max(0, min(w - 1, int(b[0]))), max(0, min(h - 1, int(b[1])))
        bx2, by2 = max(bx1 + 1, min(w, int(b[2]))), max(by1 + 1, min(h, int(b[3])))
        score = float(conf_arr[idx]) if (conf_arr is not None and idx < len(conf_arr)) else 0.90
        if score < float(min_conf):
            continue
        poly_area = abs(float(cv2.contourArea(poly_pts)))
        skin_ratio = _bbox_skin_ratio(eff_skin, (bx1, by1, bx2, by2), w, h)
        yc = (by1 + by2) * 0.5
        prefilter_ok = (
            (bx2 - bx1) >= min_box_px
            and (by2 - by1) >= min_box_px
            and by2 >= h * 0.10
            and not (yc < h * 0.14 and score < 0.35)
            and float(min_box_px * min_box_px) <= poly_area <= max_poly_area
            and not (score < 0.40 and skin_ratio < 0.12)
        )
        cls_id = int(cls_arr[idx]) if (cls_arr is not None and idx < len(cls_arr)) else 0
        raw_name = names.get(cls_id, "penis") if isinstance(names, dict) else "penis"
        label = "penis" if str(raw_name).lower() in ("genital", "penis", "0", "") else str(raw_name).lower()
        mask_u8 = np.zeros((h, w), dtype=np.uint8)
        cv2.fillPoly(mask_u8, [poly_pts], 255)
        raw_items.append({
            "bbox": (bx1, by1, bx2, by2), "label": label, "conf_b": score,
            "poly_pts": poly_pts, "mask_u8": mask_u8,
            "mask_area_ratio": float(np.count_nonzero(mask_u8)) / float(max(1, w * h)),
            "skin_ratio": skin_ratio, "would_pass_models_prefilter": prefilter_ok, "nms_suppressed": False,
        })

    raw_items.sort(key=lambda it: float(it["conf_b"]), reverse=True)
    kept: List[Dict[str, Any]] = []
    for cand in raw_items:
        if not cand["would_pass_models_prefilter"]:
            continue
        if any(
            m["label"] == cand["label"]
            and (_box_iou(cand["bbox"], m["bbox"]) >= 0.35 or _box_iomin(cand["bbox"], m["bbox"]) >= 0.55)
            for m in kept
        ):
            cand["nms_suppressed"] = True
        else:
            kept.append(cand)
    return raw_items


def _best_deep_match(bbox: Tuple[int, int, int, int], deep_cands: Sequence[Tuple[Tuple[int, int, int, int], str, float]]):
    best_iou, best_iomin, best_conf = 0.0, 0.0, None
    for d_box, _, d_score in deep_cands:
        iou = float(_box_iou(bbox, d_box))
        iomin = float(_box_iomin(bbox, d_box))
        if (iou, iomin, float(d_score)) > (best_iou, best_iomin, best_conf or -1.0):
            best_iou, best_iomin, best_conf = iou, iomin, float(d_score)
    return best_iou, best_iomin, best_conf


def classify_candidate_route(
    cand: Dict[str, Any],
    *,
    has_fastpath: bool,
    deep_cands: Sequence[Tuple[Tuple[int, int, int, int], str, float]],
    eff_skin: np.ndarray,
    img_w: int,
    img_h: int,
    get_hands_fn: Callable[[], List[Tuple[int, int, int, int]]],
) -> Tuple[str, bool, float, float, Optional[float]]:
    """단일 후보의 라우트(6갈래)와 Case A 통과 여부를 계산합니다."""
    bbox = cand["bbox"]
    iou_ab, iomin_ab, conf_a = _best_deep_match(bbox, deep_cands)
    if not cand["would_pass_models_prefilter"] or cand["nms_suppressed"]:
        return "prefilter_drop", False, iou_ab, iomin_ab, conf_a
    if has_fastpath and float(cand["conf_b"]) >= 0.25:
        return "fastpath", False, iou_ab, iomin_ab, conf_a
    matched_ab = bool(deep_cands) and (iou_ab >= 0.15 or iomin_ab >= 0.25)
    if matched_ab:
        return "ab_consensus", False, iou_ab, iomin_ab, conf_a

    item = (bbox, cand["label"], float(cand["conf_b"]), cand["poly_pts"])
    has_existing = bool(deep_cands)
    if not _passes_case_a_rescue(item, has_existing=has_existing, eff_skin=eff_skin, img_h=img_h):
        return "below_caseA", False, iou_ab, iomin_ab, conf_a
    if not has_existing:
        return "caseA_solo", True, iou_ab, iomin_ab, conf_a

    top_primary = max(deep_cands, key=_primary_rank)[0]
    tp_yc = (top_primary[1] + top_primary[3]) * 0.5
    s_yc = (bbox[1] + bbox[3]) * 0.5
    if float(s_yc) < (float(img_h) * 0.14) and float(cand["conf_b"]) < 0.65:
        return "below_caseA", False, iou_ab, iomin_ab, conf_a
    s_y2r = float(bbox[3]) / float(max(1, img_h))
    if s_yc > tp_yc + 20.0 and s_y2r > 0.82 and float(cand["conf_b"]) < 0.58:
        if not _has_hand_between_boxes(top_primary, bbox, get_hands_fn()):
            return "below_caseA", False, iou_ab, iomin_ab, conf_a
    return "caseA_secondary", True, iou_ab, iomin_ab, conf_a


def _write_jsonl_atomic(jsonl_path: Path, rows: Sequence[Dict[str, Any]]) -> None:
    jsonl_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = jsonl_path.with_name(f".{jsonl_path.name}.{uuid.uuid4().hex[:8]}.tmp")
    text = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)
    try:
        tmp_path.write_text(text, encoding="utf-8")
        os.replace(tmp_path, jsonl_path)
    finally:
        if tmp_path.exists():
            tmp_path.unlink(missing_ok=True)


def load_ledger(jsonl_path: Path) -> List[Dict[str, Any]]:
    path = Path(jsonl_path)
    if not path.is_file():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def update_candidate_label(
    jsonl_path: Path,
    candidate_id: str,
    label: Optional[int],
    fp_type: Optional[str] = None,
) -> Dict[str, Any]:
    """장부에서 `candidate_id`의 `label`/`fp_type`을 원자적으로 갱신합니다."""
    rows = load_ledger(jsonl_path)
    updated: Optional[Dict[str, Any]] = None
    for row in rows:
        if row.get("candidate_id") == candidate_id:
            row["label"] = None if label is None else int(label)
            row["fp_type"] = fp_type if fp_type else None
            updated = row
            break
    if updated is None:
        raise KeyError(f"candidate_id를 찾을 수 없습니다: {candidate_id}")
    _write_jsonl_atomic(Path(jsonl_path), rows)
    return updated


def scan_images_to_ledger(
    image_paths: Sequence[Path],
    out_dir: Path,
    *,
    roster: str = "trio_love",
    conf_b_min: float = 0.05,
    conf_a_min: float = 0.16,
    version: str = "det_v2_ledger1",
    split: str = "unseen_5char",
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
) -> Dict[str, Any]:
    """이미지 목록을 Detector A + B(conf=0.05)로 스캔해 장부·마스크·크롭·요약을 저장합니다."""
    out_root = Path(out_dir)
    masks_dir, crops_dir = out_root / "masks", out_root / "crops"
    masks_dir.mkdir(parents=True, exist_ok=True)
    crops_dir.mkdir(parents=True, exist_ok=True)
    fastpath_conf = float(os.environ.get("PLEPA_YOLO_FASTPATH_CONF", "0.92"))
    seg_model = get_custom_censor_seg_model()

    rows: List[Dict[str, Any]] = []
    errors: List[Dict[str, str]] = []
    route_counts: Counter[str] = Counter()
    case_a_by_char: Dict[str, Dict[str, int]] = {}
    images_no_b = images_no_b_with_a = images_case_a = images_solo = images_sec = 0

    for i, img_path in enumerate(image_paths, start=1):
        p = Path(img_path)
        if progress_cb:
            progress_cb(i, len(image_paths), p.name)
        try:
            with Image.open(p) as opened:
                img_rgb = opened.convert("RGB")
            w, h = img_rgb.size
            meta = _parse_image_meta(p)
            pose_cat = get_pose_category(meta["pose_code"], roster=roster) if meta["pose_code"] else None
            skin_np = get_skin_mask(np.array(img_rgb, dtype=np.uint8))
            raw_b = infer_raw_detector_b_candidates(img_rgb, seg_model, min_conf=conf_b_min, skin_np=skin_np)
            deep_cands = _detect_target_candidates(
                img_rgb, targets=("penis",), min_confidence=conf_a_min,
                pose_code=meta["pose_code"], roster=roster, skin_np=skin_np, pose_cat=pose_cat,
            )
            if not raw_b:
                images_no_b += 1
                if deep_cands:
                    images_no_b_with_a += 1
                continue

            has_fastpath = any(
                c["would_pass_models_prefilter"] and not c["nms_suppressed"] and float(c["conf_b"]) >= fastpath_conf
                for c in raw_b
            )
            cached_hands: Optional[List[Tuple[int, int, int, int]]] = None

            def _get_hands() -> List[Tuple[int, int, int, int]]:
                nonlocal cached_hands
                if cached_hands is None:
                    cached_hands = _detect_hands_boxes(img_rgb)
                return cached_hands

            img_has_solo = img_has_sec = False
            for idx, cand in enumerate(raw_b):
                route, pass_ca, iou_ab, iomin_ab, conf_a = classify_candidate_route(
                    cand, has_fastpath=has_fastpath, deep_cands=deep_cands,
                    eff_skin=skin_np, img_w=w, img_h=h, get_hands_fn=_get_hands,
                )
                route_counts[route] += 1
                if route == "caseA_solo":
                    img_has_solo = True
                elif route == "caseA_secondary":
                    img_has_sec = True
                cid = f"{meta['image_id']}__{idx}"
                bx1, by1, bx2, by2 = cand["bbox"]
                mask_rel, tight_rel, ctx_rel = f"masks/{cid}.png", f"crops/{cid}_13x.jpg", f"crops/{cid}_30x.jpg"
                Image.fromarray(cand["mask_u8"], mode="L").save(out_root / mask_rel)
                save_candidate_crops(img_rgb, cand["bbox"], cand["mask_u8"], out_root / tight_rel, out_root / ctx_rel)
                edge_dist = round(float(min(bx1, by1, w - bx2, h - by2)) / float(max(1, min(w, h))), 5)
                rows.append({
                    "candidate_id": cid, "image_id": meta["image_id"], "image_path": str(p),
                    "character": meta["character"], "pose_code": meta["pose_code"], "pose_cat": pose_cat,
                    "people_expected": meta["people_expected"], "targets_expected": meta["targets_expected"],
                    "route": route, "would_pass_case_a": pass_ca,
                    "would_pass_models_prefilter": bool(cand["would_pass_models_prefilter"] and not cand["nms_suppressed"]),
                    "conf_b": round(float(cand["conf_b"]), 6),
                    "conf_a": None if conf_a is None else round(float(conf_a), 6),
                    "iou_ab": round(float(iou_ab), 5), "iomin_ab": round(float(iomin_ab), 5),
                    "bbox": [bx1, by1, bx2, by2], "img_size": [w, h],
                    "area_ratio": round(float((bx2 - bx1) * (by2 - by1)) / float(max(1, w * h)), 6),
                    "mask_area_ratio": round(float(cand["mask_area_ratio"]), 6),
                    "skin_ratio": round(float(cand["skin_ratio"]), 5), "edge_dist": edge_dist,
                    "mask_path": mask_rel, "crop_tight_path": tight_rel, "crop_ctx_path": ctx_rel,
                    "label": None, "fp_type": None, "version": version, "split": split,
                })
            if img_has_solo or img_has_sec:
                images_case_a += 1
                ch = case_a_by_char.setdefault(meta["character"], {"images": 0, "solo": 0, "secondary": 0})
                ch["images"] += 1
                if img_has_solo:
                    images_solo += 1
                    ch["solo"] += 1
                if img_has_sec:
                    images_sec += 1
                    ch["secondary"] += 1
        except Exception as exc:
            errors.append({"image_path": str(p), "error": str(exc)})

    _write_jsonl_atomic(out_root / "candidates.jsonl", rows)
    summary = {
        "version": version, "split": split, "roster": roster, "conf_b_min": conf_b_min,
        "images_total": len(image_paths), "images_error": len(errors),
        "images_no_b_cand": images_no_b, "images_no_b_with_a": images_no_b_with_a,
        "images_with_case_a": images_case_a, "images_with_case_a_solo": images_solo,
        "images_with_case_a_secondary": images_sec,
        "candidates_total": len(rows),
        "candidates_mid_005_092": sum(1 for r in rows if 0.05 <= float(r["conf_b"]) < 0.92),
        "route_counts": dict(sorted(route_counts.items())),
        "case_a_by_char": dict(sorted(case_a_by_char.items())),
        "errors": errors,
    }
    (out_root / "scan_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary
