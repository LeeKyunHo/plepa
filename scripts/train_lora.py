"""RTX 4060 Ti 8GB VRAM SDXL LoRA 학습 실행기 (sd-scripts 별도 venv 래퍼 + VRAM/속도 계측)."""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lora_tools.dataset_checks import ensure_outside_repo  # noqa: E402
from lora_tools.train_config import (  # noqa: E402
    DEFAULT_BASE_MODEL,
    PROFILES,
    build_sdxl_train_config,
    write_train_configs,
)

DEFAULT_TRAINER_DIR = Path.home() / "lora_trainer"
VRAM_PRECHECK_WARN_MIB = 1500
VRAM_SPILL_WARN_MIB = 7600
SLOW_STEP_WARN_SEC = 6.0


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp_{uuid.uuid4().hex[:8]}_{path.name}"
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def parse_nvidia_smi_used_mib(text: str) -> Optional[int]:
    """nvidia-smi --query-gpu=memory.used --format=csv,noheader,nounits 출력을 정수로 파싱합니다."""
    for line in text.splitlines():
        val = line.strip().split(",", 1)[0].strip()
        if val.isdigit():
            return int(val)
    return None


def query_gpu_used_mib() -> Optional[int]:
    try:
        proc = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if proc.returncode == 0:
            return parse_nvidia_smi_used_mib(proc.stdout)
    except Exception:
        return None
    return None


def _poll_peak_vram(stop_evt: threading.Event, holder: Dict[str, int], interval_sec: float = 2.0) -> None:
    peak = holder.get("peak_mib", 0)
    while not stop_evt.wait(interval_sec):
        used = query_gpu_used_mib()
        if used is not None and used > peak:
            peak = used
            holder["peak_mib"] = peak


def build_train_command(
    *,
    trainer_dir: Path,
    dataset_toml: Path,
    train_toml: Path,
    resume_state: Optional[Path] = None,
) -> Tuple[List[str], Path, Path]:
    py_exe = trainer_dir / ".venv" / "Scripts" / "python.exe"
    script_path = trainer_dir / "sd-scripts" / "sdxl_train_network.py"
    cmd = [
        str(py_exe),
        str(script_path),
        "--dataset_config",
        str(dataset_toml),
        "--config_file",
        str(train_toml),
    ]
    if resume_state is not None:
        cmd.extend(["--resume", str(resume_state)])
    return cmd, py_exe, script_path


def run_train(
    *,
    dataset_dir: Path,
    output_dir: Path,
    output_name: str,
    base_model: Path = DEFAULT_BASE_MODEL,
    profile: str = "standard",
    trainer_dir: Path = DEFAULT_TRAINER_DIR,
    epochs: int = 10,
    network_dim: int = 16,
    network_alpha: int = 8,
    learning_rate: float = 1e-4,
    text_encoder_lr: float = 2e-5,
    save_every_n_epochs: int = 2,
    rehearsal_steps: int = 0,
    resume_state: Optional[Path] = None,
    dry_run: bool = False,
    repo_root: Path = REPO_ROOT,
) -> Dict[str, Any]:
    out_res = ensure_outside_repo(output_dir, repo_root, "학습 출력 경로")
    bundle = build_sdxl_train_config(
        base_model=base_model,
        dataset_dir=dataset_dir,
        output_dir=out_res,
        output_name=output_name,
        repo_root=repo_root,
        profile=profile,
        epochs=epochs,
        network_dim=network_dim,
        network_alpha=network_alpha,
        learning_rate=learning_rate,
        text_encoder_lr=text_encoder_lr,
        save_every_n_epochs=save_every_n_epochs,
        rehearsal_steps=rehearsal_steps,
    )
    config_dir = out_res / "configs"
    ds_toml, tr_toml = config_dir / "dataset_config.toml", config_dir / "train_config.toml"
    cmd, py_exe, script_path = build_train_command(
        trainer_dir=trainer_dir, dataset_toml=ds_toml, train_toml=tr_toml, resume_state=resume_state,
    )

    warnings = list(bundle["warnings"])
    used_before = query_gpu_used_mib()
    if used_before is not None and used_before > VRAM_PRECHECK_WARN_MIB:
        warnings.append(f"현재 GPU VRAM 사용량 높음: {used_before} MiB (학습 전 ComfyUI/Ollama 종료 권장)")
    if not py_exe.is_file():
        warnings.append(f"학습 venv Python 없음: {py_exe}")
    if not script_path.is_file():
        warnings.append(f"sdxl_train_network.py 없음: {script_path}")
    if not base_model.is_file():
        warnings.append(f"베이스 모델 파일 없음: {base_model}")

    result: Dict[str, Any] = {
        "dry_run": dry_run,
        "profile": profile,
        "output_dir": str(out_res),
        "output_name": output_name,
        "base_model": str(base_model),
        "total_images": bundle["total_images"],
        "total_weighted_per_epoch": bundle["total_weighted_per_epoch"],
        "estimate": bundle["estimate"],
        "vram_before_mib": used_before,
        "command": cmd,
        "warnings": warnings,
    }
    if dry_run:
        result["dataset_toml_preview"] = bundle["dataset_toml"]
        result["train_toml_preview"] = bundle["train_toml"]
        return result

    if not py_exe.is_file() or not script_path.is_file():
        raise FileNotFoundError("sd-scripts 학습 환경이 준비되지 않았습니다.")
    if not base_model.is_file():
        raise FileNotFoundError(f"베이스 모델이 없습니다: {base_model}")
    if resume_state is not None and not resume_state.is_dir():
        raise FileNotFoundError(f"재개 상태 폴더가 없습니다: {resume_state}")

    write_train_configs(bundle, config_dir)
    holder = {"peak_mib": used_before or 0}
    stop_evt = threading.Event()
    poller = threading.Thread(target=_poll_peak_vram, args=(stop_evt, holder), daemon=True)
    poller.start()
    t0 = time.time()
    try:
        proc = subprocess.run(cmd, cwd=str(trainer_dir / "sd-scripts"))
    finally:
        stop_evt.set()
        poller.join(timeout=3.0)

    duration_sec = round(time.time() - t0, 2)
    steps = max(1, int(bundle["estimate"]["total_steps"]))
    sec_per_step = round(duration_sec / steps, 3)
    if holder["peak_mib"] > VRAM_SPILL_WARN_MIB:
        warnings.append(f"최대 VRAM {holder['peak_mib']} MiB > {VRAM_SPILL_WARN_MIB} MiB (Windows 공유 메모리 스필 위험)")
    if rehearsal_steps == 0 and sec_per_step > SLOW_STEP_WARN_SEC:
        warnings.append(f"스텝당 시간 {sec_per_step}s > {SLOW_STEP_WARN_SEC}s (모델 로딩/캐싱 포함, 스필 의심)")

    metrics = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "returncode": proc.returncode,
        "duration_sec": duration_sec,
        "planned_steps": steps,
        "sec_per_step": sec_per_step,
        "sec_per_step_note": "includes model loading and caching",
        "peak_vram_mib": holder["peak_mib"],
        "profile": profile,
        "rehearsal_steps": rehearsal_steps,
        "warnings": warnings,
    }
    _atomic_write_json(out_res / "run_metrics.json", metrics)
    result["metrics"] = metrics
    if proc.returncode != 0:
        raise RuntimeError(f"sdxl_train_network.py 실패 (rc={proc.returncode})")
    return result


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="RTX 4060 Ti 8GB SDXL LoRA 학습 실행기")
    ap.add_argument("--dataset-dir", type=Path, required=True)
    ap.add_argument("--output-dir", type=Path, required=True)
    ap.add_argument("--output-name", required=True)
    ap.add_argument("--base-model", type=Path, default=DEFAULT_BASE_MODEL)
    ap.add_argument("--profile", choices=PROFILES, default="standard")
    ap.add_argument("--trainer-dir", type=Path, default=DEFAULT_TRAINER_DIR)
    ap.add_argument("--epochs", type=int, default=10)
    ap.add_argument("--network-dim", type=int, default=16)
    ap.add_argument("--network-alpha", type=int, default=8)
    ap.add_argument("--learning-rate", type=float, default=1e-4)
    ap.add_argument("--text-encoder-lr", type=float, default=2e-5)
    ap.add_argument("--save-every-n-epochs", type=int, default=2)
    ap.add_argument("--rehearsal", type=int, default=0, help="0보다 크면 해당 스텝만 리허설 계측")
    ap.add_argument("--resume", type=Path, default=None, help="재개할 state 폴더 경로")
    ap.add_argument("--dry-run", action="store_true")
    return ap


def main() -> None:
    args = build_parser().parse_args()
    res = run_train(
        dataset_dir=args.dataset_dir,
        output_dir=args.output_dir,
        output_name=args.output_name,
        base_model=args.base_model,
        profile=args.profile,
        trainer_dir=args.trainer_dir,
        epochs=args.epochs,
        network_dim=args.network_dim,
        network_alpha=args.network_alpha,
        learning_rate=args.learning_rate,
        text_encoder_lr=args.text_encoder_lr,
        save_every_n_epochs=args.save_every_n_epochs,
        rehearsal_steps=args.rehearsal,
        resume_state=args.resume,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
