"""에폭별 OC LoRA ComfyUI 동일 시드 평가 그리드 생성 CLI."""
from __future__ import annotations

import argparse
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lora_tools.caption_rules import load_character_config  # noqa: E402
from lora_tools.dataset_checks import ensure_outside_repo  # noqa: E402
from lora_tools.grid import (  # noqa: E402
    DEFAULT_NEG,
    DEFAULT_TEST_PROMPTS,
    EvalCell,
    build_eval_matrix,
    render_xy_sheets,
    score_eval_results,
)

DEFAULT_CKPT = "anim8Draw_v70f.fp16.safetensors"


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp_{uuid.uuid4().hex[:8]}_{path.name}"
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def _parse_int_csv(text: str) -> List[int]:
    vals = [int(x.strip()) for x in text.split(",") if x.strip()]
    if not vals:
        raise ValueError(f"비어 있는 숫자 목록: {text!r}")
    return vals


def resolve_epoch_lora_files(
    lora_dir: Path,
    epochs: Sequence[int],
    output_name: Optional[str] = None,
    *,
    max_epoch: Optional[int] = None,
) -> Tuple[List[Tuple[str, str]], List[int]]:
    """에폭 번호에 대응하는 .safetensors 파일을 정확히 매칭하고 누락 에폭 목록도 반환합니다."""
    if not lora_dir.is_dir():
        return [], list(epochs)
    final_ep = max_epoch if max_epoch is not None else (max(epochs) if epochs else None)
    all_files = {p.name: p for p in lora_dir.iterdir() if p.is_file() and p.suffix.lower() == ".safetensors"}
    matched: List[Tuple[str, str]] = []
    missing: List[int] = []
    for ep in epochs:
        if output_name:
            cands = [f"{output_name}-{ep:06d}.safetensors", f"{output_name}-{ep:02d}.safetensors"]
            if final_ep is not None and ep == final_ep:
                cands.append(f"{output_name}.safetensors")
            found = next((name for name in cands if name in all_files), None)
        else:
            found = next(
                (name for name in sorted(all_files) if name.endswith(f"-{ep:06d}.safetensors") or name.endswith(f"-{ep:02d}.safetensors")),
                None,
            )
        if found is not None:
            matched.append((f"ep{ep:02d}", found))
        else:
            missing.append(ep)
    return matched, missing


def build_cell_workflow(cell: EvalCell, *, ckpt: str, output_prefix: str = "lora_eval/cell") -> Dict[str, Any]:
    """기존 plepa_engine.workflow_templates.build_sdxl_workflow를 수정 없이 재사용합니다."""
    from plepa_engine.workflow_templates import build_sdxl_workflow

    return build_sdxl_workflow(
        positive_prompt=cell.prompt,
        negative_prompt=DEFAULT_NEG,
        output_prefix=output_prefix,
        seed=cell.seed,
        width=832,
        height=1216,
        steps=28,
        cfg=5.0,
        ckpt_name=ckpt,
        lora_name=cell.lora_name,
        lora_weight=cell.lora_weight,
        use_face_detailer=False,
        use_hand_detailer=False,
    )


def run_eval_grid(
    *,
    lora_dir: Path,
    char_config_path: Path,
    out_dir: Path,
    epochs: Sequence[int] = (4, 6, 8, 10),
    output_name: Optional[str] = None,
    ckpt: str = DEFAULT_CKPT,
    lora_weight: float = 0.8,
    seeds: Sequence[int] = (101, 202, 303),
    comfy_url: str = "http://127.0.0.1:8188",
    dry_run: bool = False,
    repo_root: Path = REPO_ROOT,
    read_tags_fn: Optional[Callable[[Path], Dict[str, float]]] = None,
) -> Dict[str, Any]:
    safe_out = ensure_outside_repo(out_dir, repo_root, "평가 출력 경로")
    char_cfg = load_character_config(char_config_path)
    lora_files, missing_epochs = resolve_epoch_lora_files(lora_dir, epochs, output_name=output_name, max_epoch=max(epochs) if epochs else None)
    cells = build_eval_matrix(
        trigger_token=char_cfg["trigger_token"],
        lora_files=lora_files,
        seeds=seeds,
        lora_weight=lora_weight,
        prompts=DEFAULT_TEST_PROMPTS,
        include_base=True,
    )
    plan: Dict[str, Any] = {
        "dry_run": dry_run,
        "character": char_cfg["name"],
        "trigger_token": char_cfg["trigger_token"],
        "ckpt": ckpt,
        "lora_weight": lora_weight,
        "lora_files": lora_files,
        "missing_epochs": missing_epochs,
        "epochs": list(epochs),
        "seeds": list(seeds),
        "total_cells": len(cells),
        "out_dir": str(safe_out),
    }
    if dry_run:
        return plan

    from plepa_engine.comfy_client import ComfyClient

    if read_tags_fn is None:
        from plepa_engine.qa_tags import read_tags as _default_read_tags

        read_tags_fn = _default_read_tags

    server_addr = comfy_url.strip().removeprefix("http://").removeprefix("https://").rstrip("/")
    client = ComfyClient(server_addr)
    img_dir = safe_out / "images"
    img_dir.mkdir(parents=True, exist_ok=True)
    image_map: Dict[Tuple[str, str], Path] = {}
    tag_results: Dict[str, Dict[str, float]] = {}
    failed_cells: List[Dict[str, str]] = []

    for cell in cells:
        try:
            wf = build_cell_workflow(cell, ckpt=ckpt, output_prefix=f"lora_eval/{char_cfg['trigger_token']}")
            dst = img_dir / cell.filename
            client.generate_image(workflow=wf, output_path=dst)
            image_map[(cell.label, f"{cell.prompt_key}_s{cell.seed}")] = dst
            tag_results[cell.filename] = read_tags_fn(dst)
        except Exception as exc:
            failed_cells.append({"cell": cell.filename, "error": f"{type(exc).__name__}: {exc}"})

    row_labels = ["base"] + [lbl for lbl, _ in lora_files]
    col_labels = [f"{pk}_s{s}" for pk, _ in DEFAULT_TEST_PROMPTS for s in seeds]
    sheets = render_xy_sheets(row_labels=row_labels, col_labels=col_labels, image_map=image_map, out_dir=safe_out)
    scores = score_eval_results(
        cells=cells,
        tag_results=tag_results,
        core_eval_tags=char_cfg.get("core_eval_tags", []),
        watched_train_outfits=char_cfg.get("outfit_tags_to_watch", []),
    )
    summary = {**plan, "failed_cells": failed_cells, "sheets": [str(p) for p in sheets], "scores": scores}
    _atomic_write_json(safe_out / "eval_summary.json", summary)
    return summary


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="에폭별 OC LoRA ComfyUI 비교 그리드 실행기")
    ap.add_argument("--lora-dir", type=Path, required=True)
    ap.add_argument("--char-config", type=Path, required=True)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--output-name", default=None)
    ap.add_argument("--epochs", default="4,6,8,10")
    ap.add_argument("--ckpt", default=DEFAULT_CKPT)
    ap.add_argument("--lora-weight", type=float, default=0.8)
    ap.add_argument("--seeds", default="101,202,303")
    ap.add_argument("--comfy-url", default="http://127.0.0.1:8188")
    ap.add_argument("--dry-run", action="store_true")
    return ap


def main() -> None:
    args = build_parser().parse_args()
    res = run_eval_grid(
        lora_dir=args.lora_dir,
        char_config_path=args.char_config,
        out_dir=args.out_dir,
        epochs=_parse_int_csv(args.epochs),
        output_name=args.output_name,
        ckpt=args.ckpt,
        lora_weight=args.lora_weight,
        seeds=_parse_int_csv(args.seeds),
        comfy_url=args.comfy_url,
        dry_run=args.dry_run,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
