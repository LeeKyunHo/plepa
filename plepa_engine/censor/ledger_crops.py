"""
plepa_engine.censor.ledger_crops
후보 장부 검수용 정사각형 크롭(1.3배 밀착 / 3.0배 주변 컨텍스트) 계산 및 오버레이 저장 유틸리티.
원본 이미지는 절대 수정하지 않습니다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence, Tuple

import cv2
import numpy as np
from PIL import Image


def compute_square_crop_box(
    bbox: Sequence[int],
    img_w: int,
    img_h: int,
    scale_factor: float,
    min_size: int = 0,
) -> Tuple[int, int, int, int]:
    """후보 BBox 긴 변 × `scale_factor` 정사각형 크롭 좌표를 이미지 경계 안으로 클램핑해 반환합니다."""
    w = max(1, int(img_w))
    h = max(1, int(img_h))
    x1, y1, x2, y2 = [float(v) for v in bbox[:4]]
    bw = max(1.0, x2 - x1)
    bh = max(1.0, y2 - y1)
    cx = (x1 + x2) * 0.5
    cy = (y1 + y2) * 0.5

    side = max(int(round(max(bw, bh) * float(scale_factor))), int(min_size))
    side = max(1, min(side, max(w, h)))

    sx = min(side, w)
    sy = min(side, h)
    rx1 = int(round(cx - sx * 0.5))
    ry1 = int(round(cy - sy * 0.5))
    if rx1 < 0:
        rx1 = 0
    elif rx1 + sx > w:
        rx1 = w - sx
    if ry1 < 0:
        ry1 = 0
    elif ry1 + sy > h:
        ry1 = h - sy
    return (rx1, ry1, rx1 + sx, ry1 + sy)


def render_candidate_crop(
    img_rgb: Image.Image,
    bbox: Sequence[int],
    mask_u8: Optional[np.ndarray],
    crop_box: Tuple[int, int, int, int],
) -> Image.Image:
    """크롭 영역에 얇은 시안 외곽선(마스크 윤곽 + BBox)을 얹은 새 PIL RGB 이미지를 반환합니다."""
    rx1, ry1, rx2, ry2 = crop_box
    arr = np.array(img_rgb.crop((rx1, ry1, rx2, ry2)).convert("RGB"), dtype=np.uint8).copy()
    ch, cw = arr.shape[:2]
    color = (0, 235, 255)  # RGB cyan
    thickness = 2 if max(cw, ch) >= 480 else 1

    if mask_u8 is not None and mask_u8.size > 0:
        m_crop = mask_u8[ry1:ry2, rx1:rx2]
        if m_crop.shape[:2] == (ch, cw) and np.any(m_crop > 0):
            contours, _ = cv2.findContours((m_crop > 0).astype(np.uint8), cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
            if contours:
                cv2.drawContours(arr, contours, -1, color, thickness, lineType=cv2.LINE_AA)

    bx1 = max(0, min(cw - 1, int(bbox[0]) - rx1))
    by1 = max(0, min(ch - 1, int(bbox[1]) - ry1))
    bx2 = max(0, min(cw - 1, int(bbox[2]) - rx1))
    by2 = max(0, min(ch - 1, int(bbox[3]) - ry1))
    cv2.rectangle(arr, (bx1, by1), (bx2, by2), (255, 210, 60), 1, lineType=cv2.LINE_AA)
    return Image.fromarray(arr, mode="RGB")


def save_candidate_crops(
    img_rgb: Image.Image,
    bbox: Sequence[int],
    mask_u8: Optional[np.ndarray],
    out_tight: Path,
    out_ctx: Path,
    *,
    tight_scale: float = 1.3,
    ctx_scale: float = 3.0,
    ctx_min_size: int = 320,
    quality: int = 92,
) -> Tuple[Tuple[int, int, int, int], Tuple[int, int, int, int]]:
    """1.3배 밀착 크롭과 3.0배(최소 320px) 컨텍스트 크롭을 JPEG로 저장합니다."""
    w, h = img_rgb.size
    tight_box = compute_square_crop_box(bbox, w, h, tight_scale, min_size=0)
    ctx_box = compute_square_crop_box(bbox, w, h, ctx_scale, min_size=ctx_min_size)
    out_tight.parent.mkdir(parents=True, exist_ok=True)
    out_ctx.parent.mkdir(parents=True, exist_ok=True)
    render_candidate_crop(img_rgb, bbox, mask_u8, tight_box).save(out_tight, "JPEG", quality=quality)
    render_candidate_crop(img_rgb, bbox, mask_u8, ctx_box).save(out_ctx, "JPEG", quality=quality)
    return tight_box, ctx_box
