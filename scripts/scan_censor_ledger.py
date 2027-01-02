"""
scripts/scan_censor_ledger.py
미학습 5캐릭터(jny, ryn, sra, srn, yri) 원본(*_origin) 368장을 탐지기 A+B(conf=0.05)로 스캔해
Case A 발동 분모와 전체 후보 장부(candidates.jsonl, masks/, crops/, scan_summary.json)를 생성합니다.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import sys
import time
import urllib.request

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

DEFAULT_CHARS = ("jny", "ryn", "sra", "srn", "yri")
DEFAULT_OUT_DIR = ROOT_DIR / "agent_runs" / "20270102_censor_ledger"
DEFAULT_COMFY_QUEUE_URL = "http://127.0.0.1:8188/queue"


def check_comfy_idle(queue_url: str = DEFAULT_COMFY_QUEUE_URL, timeout: float = 3.0) -> tuple[bool, str]:
    """ComfyUI 큐가 유휴 상태인지 확인합니다(연결 불가 시 안내 문자열 반환)."""
    try:
        with urllib.request.urlopen(queue_url, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        running = len(data.get("queue_running") or [])
        pending = len(data.get("queue_pending") or [])
        return (running == 0 and pending == 0), f"running={running} pending={pending}"
    except Exception as exc:
        return True, f"unreachable({exc.__class__.__name__})"


def collect_origin_images(roster: str, chars: tuple[str, ...]) -> list[Path]:
    assets_root = ROOT_DIR / "projects" / roster / "assets"
    files: list[Path] = []
    for ch in chars:
        origin_dir = assets_root / f"{ch}_origin"
        if not origin_dir.is_dir():
            continue
        files.extend(sorted(p for p in origin_dir.rglob("*.webp") if p.is_file()))
    return files


def main() -> int:
    parser = argparse.ArgumentParser(description="탐지기 A+B(conf=0.05) 후보 장부 스캔 및 Case A 분모 집계")
    parser.add_argument("--roster", default="trio_love")
    parser.add_argument("--chars", default=",".join(DEFAULT_CHARS))
    parser.add_argument("--out-dir", default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--conf-b-min", type=float, default=0.05)
    parser.add_argument("--device", default="cuda", choices=("cuda", "cpu"))
    parser.add_argument("--version", default="det_v2_ledger1")
    parser.add_argument("--split", default="unseen_5char")
    parser.add_argument("--ignore-comfy-busy", action="store_true")
    args = parser.parse_args()

    chars = tuple(c.strip() for c in args.chars.split(",") if c.strip())
    images = collect_origin_images(args.roster, chars)
    if not images:
        print(f"[ERROR] 대상 이미지가 없습니다: roster={args.roster}, chars={chars}")
        return 1

    if args.device == "cuda" and not args.ignore_comfy_busy:
        idle, status = check_comfy_idle()
        print(f"[QueueCheck] {status}")
        if not idle:
            print("[ERROR] ComfyUI GPU 작업 실행 중입니다. 유휴 상태에서 다시 실행하거나 --device cpu를 사용하세요.")
            return 2

    os.environ["PLEPA_CENSOR_DEVICE"] = args.device
    from plepa_engine.censor.candidate_ledger import scan_images_to_ledger
    from plepa_engine.censor.models import unload_censor_models

    out_dir = Path(args.out_dir)
    t0 = time.time()
    print(f"[Start] roster={args.roster} chars={chars} images={len(images)} device={args.device} out={out_dir}")

    def _progress(idx: int, total: int, name: str) -> None:
        if idx == 1 or idx % 50 == 0 or idx == total:
            elapsed = time.time() - t0
            print(f"  [{idx:3d}/{total}] {elapsed:5.1f}s  {name}", flush=True)

    try:
        summary = scan_images_to_ledger(
            images,
            out_dir,
            roster=args.roster,
            conf_b_min=args.conf_b_min,
            version=args.version,
            split=args.split,
            progress_cb=_progress,
        )
    finally:
        unload_censor_models()

    elapsed = time.time() - t0
    print(f"\n[Done] elapsed={elapsed:.1f}s")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary.get("images_error", 0) == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
