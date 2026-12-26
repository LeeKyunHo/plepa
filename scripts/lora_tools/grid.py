"""에폭별 LoRA 평가 그리드 매트릭스 생성, WebP 비교 시트 합성, WD14 점수 집계."""
from __future__ import annotations

import os
import uuid
import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

from lora_tools.caption_rules import normalize_tag

WEBP_MAX_HEIGHT = 16000
DEFAULT_TEST_PROMPTS: Tuple[Tuple[str, str], ...] = (
    ("front", "1girl, solo, upper body, facing viewer, looking at viewer, simple background, soft lighting"),
    ("side", "1girl, solo, from side, profile, upper body, looking away, simple background"),
    ("new_outfit", "1girl, solo, cowboy shot, wearing crisp white lab coat over dark turtleneck, office background"),
    ("full_body", "1girl, solo, full body, standing, contrapposto, simple outdoor street, daylight"),
)
DEFAULT_NEW_OUTFIT_TAGS = ("lab_coat", "turtleneck")
DEFAULT_NEG = "lowres, bad anatomy, bad hands, text, watermark, blurry, worst quality, low quality"


@dataclass(frozen=True)
class EvalCell:
    label: str
    lora_name: Optional[str]
    lora_weight: float
    prompt_key: str
    prompt: str
    seed: int
    filename: str


def build_eval_matrix(
    *,
    trigger_token: str,
    lora_files: Sequence[Tuple[str, str]],
    seeds: Sequence[int] = (101, 202, 303),
    lora_weight: float = 0.8,
    prompts: Sequence[Tuple[str, str]] = DEFAULT_TEST_PROMPTS,
    include_base: bool = True,
) -> List[EvalCell]:
    """(베이스 + 에폭별 LoRA) × 프롬프트 4종 × 시드 목록의 평가 셀 리스트를 생성합니다."""
    rows: List[Tuple[str, Optional[str], float]] = []
    if include_base:
        rows.append(("base", None, 0.0))
    for label, lora_name in lora_files:
        rows.append((label, lora_name, lora_weight))

    cells: List[EvalCell] = []
    for label, lora_name, weight in rows:
        for prompt_key, body in prompts:
            prompt = f"{trigger_token}, {body}" if lora_name else body
            for seed in seeds:
                fname = f"{label}__{prompt_key}__s{seed}.png"
                cells.append(
                    EvalCell(
                        label=label,
                        lora_name=lora_name,
                        lora_weight=weight,
                        prompt_key=prompt_key,
                        prompt=prompt,
                        seed=int(seed),
                        filename=fname,
                    )
                )
    return cells


def _load_font(size: int = 20) -> Any:
    for path in (r"C:\Windows\Fonts\malgun.ttf", r"C:\Windows\Fonts\arial.ttf"):
        if Path(path).is_file():
            try:
                return ImageFont.truetype(path, size)
            except Exception:
                continue
    return ImageFont.load_default()


def render_xy_sheets(
    *,
    row_labels: Sequence[str],
    col_labels: Sequence[str],
    image_map: Dict[Tuple[str, str], Path],
    out_dir: Path,
    prefix: str = "eval_grid",
    cell_size: Tuple[int, int] = (320, 464),
    max_rows_per_page: int = 8,
) -> List[Path]:
    """(행=에폭, 열=프롬프트/시드) 비교 시트를 WebP 높이 한도 이내로 페이지 분할 저장합니다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    cw, ch = cell_size
    header_h, label_w, pad = 44, 150, 8
    font = _load_font(18)
    safe_rows = max(1, min(max_rows_per_page, (WEBP_MAX_HEIGHT - header_h) // (ch + pad)))
    pages = math.ceil(len(row_labels) / safe_rows) if row_labels else 0
    saved: List[Path] = []

    for p_idx in range(pages):
        chunk = row_labels[p_idx * safe_rows : (p_idx + 1) * safe_rows]
        width = label_w + len(col_labels) * (cw + pad) + pad
        height = header_h + len(chunk) * (ch + pad) + pad
        if width > WEBP_MAX_HEIGHT:
            raise ValueError(f"비교 시트 가로 폭이 WebP 한도를 초과했습니다: {width} > {WEBP_MAX_HEIGHT}")
        canvas = Image.new("RGB", (width, height), (24, 24, 28))
        draw = ImageDraw.Draw(canvas)

        for c_idx, col in enumerate(col_labels):
            x = label_w + c_idx * (cw + pad)
            draw.text((x + 6, 12), str(col), fill=(235, 235, 240), font=font)

        for r_idx, row in enumerate(chunk):
            y = header_h + r_idx * (ch + pad)
            draw.text((10, y + ch // 2 - 10), str(row), fill=(255, 220, 140), font=font)
            for c_idx, col in enumerate(col_labels):
                x = label_w + c_idx * (cw + pad)
                img_path = image_map.get((row, col))
                if img_path and img_path.is_file():
                    with Image.open(img_path) as raw:
                        tile = raw.convert("RGB").resize((cw, ch), Image.Resampling.LANCZOS)
                    canvas.paste(tile, (x, y))
                else:
                    draw.rectangle([x, y, x + cw, y + ch], outline=(90, 90, 100), width=2)
                    draw.text((x + 12, y + ch // 2 - 10), "MISSING", fill=(220, 90, 90), font=font)

        suffix = f"_p{p_idx + 1}" if pages > 1 else ""
        out_path = out_dir / f"{prefix}{suffix}.webp"
        tmp_path = out_dir / f".tmp_{uuid.uuid4().hex[:8]}_{out_path.name}"
        try:
            canvas.save(tmp_path, format="WEBP", quality=88)
            os.replace(tmp_path, out_path)
        finally:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
        saved.append(out_path)
    return saved


def score_eval_results(
    *,
    cells: Sequence[EvalCell],
    tag_results: Dict[str, Dict[str, float]],
    core_eval_tags: Sequence[str],
    watched_train_outfits: Sequence[str] = (),
    new_outfit_tags: Sequence[str] = DEFAULT_NEW_OUTFIT_TAGS,
    threshold: float = 0.35,
) -> Dict[str, Any]:
    """에폭별 핵심 외형 검출률, 새 의상 성공률, 학습 의상 고착 건수를 집계합니다."""
    core = [normalize_tag(t) for t in core_eval_tags if normalize_tag(t)]
    train_outfits = [normalize_tag(t) for t in watched_train_outfits if normalize_tag(t)]
    new_tags = [normalize_tag(t) for t in new_outfit_tags if normalize_tag(t)]

    by_label: Dict[str, List[EvalCell]] = {}
    for c in cells:
        by_label.setdefault(c.label, []).append(c)

    summary: Dict[str, Any] = {}
    for label, group in by_label.items():
        scored = [c for c in group if c.filename in tag_results]
        core_hits = 0
        new_outfit_total = 0
        new_outfit_hits = 0
        outfit_bleed_hits = 0
        for c in scored:
            tags = {normalize_tag(k): float(v) for k, v in tag_results[c.filename].items()}
            if core and all(tags.get(t, 0.0) >= threshold for t in core):
                core_hits += 1
            if c.prompt_key == "new_outfit":
                new_outfit_total += 1
                if new_tags and any(tags.get(t, 0.0) >= threshold for t in new_tags):
                    new_outfit_hits += 1
                if train_outfits and any(tags.get(t, 0.0) >= threshold for t in train_outfits):
                    outfit_bleed_hits += 1
        summary[label] = {
            "total_cells": len(group),
            "scored_cells": len(scored),
            "core_identity_hits": core_hits,
            "core_identity_rate": round(core_hits / len(scored), 3) if scored else 0.0,
            "new_outfit_hits": new_outfit_hits,
            "new_outfit_total": new_outfit_total,
            "outfit_bleed_hits": outfit_bleed_hits,
        }
    return summary
