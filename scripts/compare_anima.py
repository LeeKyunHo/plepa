"""한 가지만 바꾼 그림을 같은 시드로 나란히 뽑는 비교 시험. 시험 파일 형식은 docs/애니마/문제_해결_방법.md를 보세요."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from plepa_engine.anima_compare import load_trial, run_trial, write_record, write_sheet  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(prog="compare_anima", description="같은 시드로 한 가지만 바꿔 비교")
    parser.add_argument("trial", type=Path, help="시험 파일(JSON)")
    parser.add_argument("--out", type=Path, default=ROOT / "output" / "compare", help="저장 폴더 (기본: output/compare)")
    parser.add_argument("--mock", action="store_true", help="ComfyUI 없이 빈 그림으로 흐름만 확인")
    args = parser.parse_args()
    out = args.out / args.trial.stem
    try:
        trial = load_trial(args.trial)
        rows = run_trial(trial, out, mock=args.mock)
    except (OSError, KeyError, ValueError, RuntimeError) as error:
        print(f"[오류] {error}")
        return 1
    print(f"비교 시트: {write_sheet(rows, out)}\n기록 틀: {write_record(trial, rows, out)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
