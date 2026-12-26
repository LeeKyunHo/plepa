"""LoRA 데이터셋 경로 안전성 가드, 이미지 품질 점검 및 원자적 폴더 저장."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import uuid
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Tuple

from PIL import Image

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
MIN_SHORT_SIDE = 768
RECOMMENDED_MIN_IMAGES = 15
RECOMMENDED_MAX_IMAGES = 25


def ensure_outside_repo(path: Path, repo_root: Path, label: str = "출력 경로") -> Path:
    """공개 저장소 내부·상위 폴더에 학습 결과/데이터셋이 섞이지 않도록 차단합니다."""
    if ".." in path.parts:
        raise ValueError(f"{label}에 상위 경로(..)를 사용할 수 없습니다: {path}")
    resolved = path.resolve()
    repo_res = repo_root.resolve()
    if resolved == repo_res or resolved.is_relative_to(repo_res) or repo_res.is_relative_to(resolved):
        raise ValueError(f"{label}는 저장소 내부 또는 상위 폴더일 수 없습니다: {resolved}")
    return resolved


def ensure_safe_input_dir(path: Path) -> Path:
    if ".." in path.parts:
        raise ValueError(f"입력 경로에 상위 경로(..)를 사용할 수 없습니다: {path}")
    if path.is_symlink():
        raise ValueError(f"입력 디렉터리는 심볼릭 링크일 수 없습니다: {path}")
    resolved = path.resolve()
    if not resolved.is_dir():
        raise FileNotFoundError(f"입력 디렉터리가 없습니다: {resolved}")
    return resolved


def list_dataset_images(input_dir: Path) -> List[Path]:
    safe_dir = ensure_safe_input_dir(input_dir)
    images: List[Path] = []
    for p in sorted(safe_dir.iterdir()):
        if p.is_symlink() or not p.is_file():
            continue
        if p.suffix.lower() in IMAGE_EXTS:
            images.append(p)
    return images


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def _bucket_label(width: int, height: int, step: int = 64, target_area: int = 1024 * 1024) -> str:
    scale = (target_area / max(width * height, 1)) ** 0.5
    bw = max(512, min(1536, round((width * scale) / step) * step))
    bh = max(512, min(1536, round((height * scale) / step) * step))
    return f"{bw}x{bh}"


def inspect_images(images: List[Path]) -> Dict[str, Any]:
    """해상도, 종횡비 버킷 분포, 저해상도 및 SHA-256 중복을 점검합니다."""
    warnings: List[str] = []
    sizes: List[Dict[str, Any]] = []
    buckets: Counter[str] = Counter()
    hashes: Dict[str, List[str]] = {}

    if not images:
        warnings.append("입력 이미지가 0장입니다.")
    elif len(images) < RECOMMENDED_MIN_IMAGES or len(images) > RECOMMENDED_MAX_IMAGES:
        warnings.append(
            f"권장 장수({RECOMMENDED_MIN_IMAGES}~{RECOMMENDED_MAX_IMAGES}장) 범위 이탈: {len(images)}장"
        )

    for img_path in images:
        try:
            with Image.open(img_path) as im:
                w, h = im.size
        except Exception as exc:
            warnings.append(f"손상 이미지 경고: {img_path.name} ({exc})")
            continue
        short_side = min(w, h)
        bucket = _bucket_label(w, h)
        buckets[bucket] += 1
        sizes.append({"file": img_path.name, "width": w, "height": h, "bucket": bucket})
        if short_side < MIN_SHORT_SIDE:
            warnings.append(f"저해상도 경고: {img_path.name} ({w}x{h}, 짧은 변 < {MIN_SHORT_SIDE}px)")
        digest = _sha256_file(img_path)
        hashes.setdefault(digest, []).append(img_path.name)

    duplicates = [names for names in hashes.values() if len(names) > 1]
    for group in duplicates:
        warnings.append(f"중복 이미지 경고(SHA-256 동일): {', '.join(group)}")

    return {
        "count": len(images),
        "buckets": dict(sorted(buckets.items())),
        "duplicates": duplicates,
        "images": sizes,
        "warnings": warnings,
    }


def write_kohya_dataset_atomic(
    *,
    out_dir: Path,
    repo_root: Path,
    repeats: int,
    trigger_token: str,
    entries: List[Tuple[Path, str]],
    summary: Dict[str, Any],
) -> Path:
    """임시 폴더에 전체 데이터셋을 작성한 뒤 원자적으로 교체합니다."""
    if repeats < 1 or repeats > 100:
        raise ValueError(f"repeats 범위 오류(1~100): {repeats}")
    target = ensure_outside_repo(out_dir, repo_root, "데이터셋 출력 경로")
    if target.exists():
        if not target.is_dir():
            raise ValueError(f"데이터셋 출력 경로가 파일로 이미 존재합니다: {target}")
        if any(target.iterdir()) and not (target / "dataset_summary.json").is_file():
            raise ValueError(f"기존 비-데이터셋 폴더 덮어쓰기를 거부합니다(dataset_summary.json 없음): {target}")
    target.parent.mkdir(parents=True, exist_ok=True)
    token = uuid.uuid4().hex[:8]
    stage = target.parent / f".tmp_stage_{token}_{target.name}"
    backup = target.parent / f".tmp_bak_{token}_{target.name}"
    subset_dir = stage / "img" / f"{repeats}_{trigger_token}"
    subset_dir.mkdir(parents=True, exist_ok=True)

    try:
        for idx, (src_path, caption) in enumerate(entries, start=1):
            stem = f"{idx:03d}_{src_path.stem}"
            dst_img = subset_dir / f"{stem}{src_path.suffix.lower()}"
            dst_txt = subset_dir / f"{stem}.txt"
            shutil.copy2(src_path, dst_img)
            dst_txt.write_text(caption, encoding="utf-8")
        summary_path = stage / "dataset_summary.json"
        summary_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

        had_target = target.exists()
        if had_target:
            os.replace(target, backup)
        try:
            os.replace(stage, target)
        except Exception:
            if had_target and backup.exists():
                os.replace(backup, target)
            raise
        if backup.exists():
            try:
                shutil.rmtree(backup)
            except Exception as exc:
                summary.setdefault("warnings", []).append(f"임시 백업 폴더 정리 실패(수동 확인 필요): {backup} ({exc})")
    except Exception:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
        raise
    return target / "img" / f"{repeats}_{trigger_token}"
