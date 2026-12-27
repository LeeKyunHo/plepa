"""RTX 4060 Ti 8GB VRAM SDXL LoRA 학습 TOML 생성기 및 사전 검증."""
from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from lora_tools.dataset_checks import ensure_outside_repo

DEFAULT_BASE_MODEL = (
    Path.home()
    / "ComfyUI_windows_portable"
    / "ComfyUI"
    / "models"
    / "checkpoints"
    / "anim8Draw_v70f.fp16.safetensors"
)
PROFILES = ("standard", "safe_fp8", "safe_fp8_te")
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp"}
EST_SEC_PER_STEP = {"standard": (1.5, 3.0), "safe_fp8": (1.8, 3.5), "safe_fp8_te": (2.0, 4.0)}
EST_VRAM_GB = {"standard": "6.5~7.5 GB", "safe_fp8": "4.5~6.0 GB", "safe_fp8_te": "6.0~7.5 GB"}


def _toml_val(val: Any) -> str:
    if isinstance(val, bool):
        return "true" if val else "false"
    if isinstance(val, (int, float)):
        return str(val)
    text = str(val).replace("\\", "/")
    if '"' in text or any(ord(ch) < 32 for ch in text):
        raise ValueError(f"TOML 문자열에 허용되지 않은 문자 포함: {text!r}")
    return f'"{text}"'


def render_toml_section(section: str, kv: Dict[str, Any]) -> str:
    lines = [f"[{section}]"] if section else []
    for key, val in kv.items():
        if val is not None:
            lines.append(f"{key} = {_toml_val(val)}")
    return "\n".join(lines) + "\n"


def _detect_subsets(dataset_dir: Path) -> Tuple[Path, List[Tuple[Path, int, int]], int, int]:
    """Kohya 구조(img/<repeats>_<token>)의 모든 서브셋 목록과 합계를 반환합니다."""
    img_root = dataset_dir / "img" if (dataset_dir / "img").is_dir() else dataset_dir
    if not img_root.is_dir():
        raise FileNotFoundError(f"데이터셋 이미지 폴더가 없습니다: {img_root}")
    subsets = [d for d in sorted(img_root.iterdir()) if d.is_dir() and re.match(r"^\d+_.+", d.name)]
    if not subsets:
        raise ValueError(f"Kohya 서브셋(<repeats>_<token>) 폴더를 찾을 수 없습니다: {img_root}")
    rows: List[Tuple[Path, int, int]] = []
    total_weighted = 0
    total_images = 0
    for sub in subsets:
        repeats = int(sub.name.split("_", 1)[0])
        if repeats < 1:
            raise ValueError(f"서브셋 repeats는 1 이상이어야 합니다: {sub.name}")
        cnt = sum(1 for p in sub.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXTS)
        if cnt > 0:
            rows.append((sub, repeats, cnt))
            total_images += cnt
            total_weighted += cnt * repeats
    if total_images == 0:
        raise ValueError(f"데이터셋 서브셋에 이미지가 없습니다: {img_root}")
    return img_root, rows, total_images, total_weighted


def detect_subset_info(dataset_dir: Path) -> Tuple[Path, int, int]:
    img_root, _, total_images, total_weighted = _detect_subsets(dataset_dir)
    return img_root, total_images, total_weighted


def estimate_training_run(
    total_weighted_per_epoch: int,
    *,
    epochs: int = 10,
    batch_size: int = 1,
    profile: str = "standard",
    rehearsal_steps: int = 0,
) -> Dict[str, Any]:
    if profile not in PROFILES:
        raise ValueError(f"지원하지 않는 profile: {profile} ({PROFILES})")
    steps_per_epoch = max(1, (total_weighted_per_epoch + batch_size - 1) // batch_size)
    total_steps = rehearsal_steps if rehearsal_steps > 0 else steps_per_epoch * epochs
    lo, hi = EST_SEC_PER_STEP[profile]
    return {
        "steps_per_epoch": steps_per_epoch,
        "total_steps": total_steps,
        "est_vram": EST_VRAM_GB[profile],
        "est_minutes_low": round((total_steps * lo) / 60.0, 1),
        "est_minutes_high": round((total_steps * hi) / 60.0, 1),
    }


def build_sdxl_train_config(
    *,
    base_model: Path,
    dataset_dir: Path,
    output_dir: Path,
    output_name: str,
    repo_root: Path,
    profile: str = "standard",
    epochs: int = 10,
    network_dim: int = 16,
    network_alpha: int = 8,
    learning_rate: float = 1e-4,
    text_encoder_lr: float = 2e-5,
    save_every_n_epochs: int = 2,
    rehearsal_steps: int = 0,
    seed: int = 42,
) -> Dict[str, Any]:
    """8GB VRAM 기준 sdxl_train_network.py TOML 딕셔너리를 생성합니다."""
    if profile not in PROFILES:
        raise ValueError(f"지원하지 않는 profile: {profile}")
    if save_every_n_epochs < 0:
        raise ValueError(f"save_every_n_epochs는 0 이상이어야 합니다: {save_every_n_epochs}")
    if not re.match(r"^[A-Za-z0-9._-]+$", output_name):
        raise ValueError(f"유효하지 않은 output_name: {output_name!r}")
    out_res = ensure_outside_repo(output_dir, repo_root, "학습 출력 경로")
    ds_res = ensure_outside_repo(dataset_dir, repo_root, "데이터셋 경로")
    _, subset_rows, total_images, total_weighted = _detect_subsets(ds_res)

    subset_blocks = "\n".join(
        f"  [[datasets.subsets]]\n  image_dir = {_toml_val(sub.resolve())}\n  num_repeats = {rep}\n"
        for sub, rep, _ in subset_rows
    )
    train_te = profile == "safe_fp8_te"
    shuffle_val = "true" if train_te else "false"
    dataset_toml = (
        "[general]\n"
        f"shuffle_caption = {shuffle_val}\n"
        "caption_extension = \".txt\"\n"
        "keep_tokens = 1\n\n"
        "[[datasets]]\n"
        "resolution = 1024\n"
        "enable_bucket = true\n"
        "bucket_reso_steps = 64\n"
        "min_bucket_reso = 512\n"
        "max_bucket_reso = 1536\n"
        "batch_size = 1\n\n"
        f"{subset_blocks}"
    )

    is_rehearsal = rehearsal_steps > 0
    train_kv: Dict[str, Any] = {
        "pretrained_model_name_or_path": base_model.resolve(),
        "output_dir": out_res,
        "output_name": output_name,
        "save_model_as": "safetensors",
        "save_precision": "fp16",
        "mixed_precision": "bf16",
        "network_module": "networks.lora",
        "network_dim": int(network_dim),
        "network_alpha": int(network_alpha),
        "network_train_unet_only": not train_te,
        "optimizer_type": "AdamW8bit",
        "learning_rate": float(learning_rate),
        "unet_lr": float(learning_rate) if train_te else None,
        "text_encoder_lr": float(text_encoder_lr) if train_te else None,
        "lr_scheduler": "cosine_with_restarts",
        "lr_scheduler_num_cycles": 1,
        "lr_warmup_steps": 0 if is_rehearsal else 50,
        "max_train_epochs": None if is_rehearsal else int(epochs),
        "max_train_steps": int(rehearsal_steps) if is_rehearsal else None,
        "save_every_n_epochs": None if is_rehearsal else (int(save_every_n_epochs) or None),
        "save_state": False if is_rehearsal else True,
        "cache_latents": True,
        "cache_latents_to_disk": True,
        "cache_text_encoder_outputs": not train_te,
        "cache_text_encoder_outputs_to_disk": not train_te,
        "gradient_checkpointing": True,
        "sdpa": True,
        "no_half_vae": True,
        "min_snr_gamma": 5.0,
        "seed": int(seed),
        "max_data_loader_n_workers": 2,
        "persistent_data_loader_workers": True,
        "fp8_base": True if train_te else None,
        "fp8_base_unet": True if profile == "safe_fp8" else None,
        "caption_dropout_rate": 0.0,
    }
    estimate = estimate_training_run(
        total_weighted,
        epochs=epochs,
        batch_size=1,
        profile=profile,
        rehearsal_steps=rehearsal_steps,
    )
    warnings = (
        ["Text Encoder + U-Net 동시 학습(safe_fp8_te): fp8_base 사용, 8GB VRAM 스필 방지를 위해 본 학습 전 --rehearsal 20 권장."]
        if train_te
        else ["TE 캐시 사용 시 U-Net만 학습되며 caption shuffle/dropout은 비활성화됩니다."]
    )
    return {
        "dataset_toml": dataset_toml,
        "train_toml": render_toml_section("", train_kv),
        "train_kv": {k: (str(v) if isinstance(v, Path) else v) for k, v in train_kv.items() if v is not None},
        "total_images": total_images,
        "total_weighted_per_epoch": total_weighted,
        "estimate": estimate,
        "warnings": warnings,
    }


def _atomic_write_text(path: Path, text: str) -> None:
    tmp = path.parent / f".tmp_{uuid.uuid4().hex[:8]}_{path.name}"
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def write_train_configs(bundle: Dict[str, Any], config_dir: Path) -> Tuple[Path, Path]:
    config_dir.mkdir(parents=True, exist_ok=True)
    ds_path = config_dir / "dataset_config.toml"
    tr_path = config_dir / "train_config.toml"
    _atomic_write_text(ds_path, bundle["dataset_toml"])
    _atomic_write_text(tr_path, bundle["train_toml"])
    return ds_path, tr_path
