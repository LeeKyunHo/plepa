"""
scripts/train_censor_verifier.py
후보 장부(candidates.jsonl) + DINOv2-small 캐시 특징으로 M5A 검증기 번들을 학습·저장하고,
실제 샘플 5건(정탐/오탐/Case A 혼합)에 대해 저장된 번들 재로드 스모크 추론을 검증합니다.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from PIL import Image
import numpy as np

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from plepa_engine.censor.candidate_ledger import load_ledger
from plepa_engine.censor.verifier_eval import filter_unique_eval_rows
from plepa_engine.censor.verifier_runtime import (
    DEFAULT_VERIFIER_MODEL_PATH,
    get_verifier_bundle,
    score_candidate_shadow,
    train_and_save_m5a_bundle,
    unload_verifier_models,
)

DEFAULT_LEDGER_DIR = ROOT_DIR / "agent_runs" / "20270102_censor_ledger"


def _pick_smoke_samples(rows):
    picks = []
    seen = set()
    targets = [
        lambda r: r.get("route") == "ab_consensus" and r.get("label") == 1,
        lambda r: r.get("route") == "caseA_solo" and r.get("label") == 1,
        lambda r: r.get("route") == "caseA_solo" and r.get("label") == 0,
        lambda r: r.get("route") == "below_caseA" and r.get("label") == 0,
        lambda r: r.get("route") == "fastpath" and r.get("label") == 1,
    ]
    for pred in targets:
        found = next((r for r in rows if pred(r) and r["candidate_id"] not in seen), None)
        if found is not None:
            picks.append(found)
            seen.add(found["candidate_id"])
    return picks


def main() -> int:
    parser = argparse.ArgumentParser(description="M5A DINOv2-small 검증기 번들 학습 및 스모크 추론")
    parser.add_argument("--ledger-dir", default=str(DEFAULT_LEDGER_DIR))
    parser.add_argument("--out", default=str(DEFAULT_VERIFIER_MODEL_PATH))
    parser.add_argument("--roster", default="trio_love")
    args = parser.parse_args()

    ledger_dir = Path(args.ledger_dir)
    out_path = Path(args.out)

    bundle = train_and_save_m5a_bundle(ledger_dir, out_path, roster=args.roster)
    print("[Trained]", json.dumps({
        "out": str(out_path),
        "version": bundle["version"],
        "train_stats": bundle["train_stats"],
        "thresholds": bundle["thresholds"],
        "size_bytes": out_path.stat().st_size,
    }, ensure_ascii=False, indent=2))

    # Reload from disk and run 5-sample live inference smoke check
    unload_verifier_models()
    reloaded = get_verifier_bundle(out_path)
    if reloaded is None:
        print("[ERROR] 저장된 번들을 다시 로드하지 못했습니다.")
        return 1

    rows, _ = filter_unique_eval_rows(load_ledger(ledger_dir / "candidates.jsonl"))
    samples = _pick_smoke_samples(rows)
    print(f"\n[SmokeTest] 실제 샘플 {len(samples)}건 재로드 추론:")
    try:
        for r in samples:
            with Image.open(r["image_path"]) as img_o:
                img_rgb = img_o.convert("RGB")
            with Image.open(ledger_dir / r["mask_path"]) as m_o:
                mask_u8 = np.asarray(m_o.convert("L"), dtype=np.uint8)
            scored = score_candidate_shadow(img_rgb, r, mask_u8, bundle=reloaded)
            print(
                f"  {r['candidate_id']:<28} route={r['route']:<14} label={r['label']} "
                f"conf_b={r['conf_b']:.3f} -> {scored}"
            )
    finally:
        unload_verifier_models()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
