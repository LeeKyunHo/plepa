"""포즈 시험 결과를 grades.json에 더하고, docs/애니마/포즈_등급표.md를 다시 만듭니다.

예: python scripts/build_pose_grades.py --add U12 5/6 --check "눈물이 또렷한지"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plepa_engine.anima_grades import GRADE_DOC, add_result, grade_doc, load_grades  # noqa: E402
from plepa_engine.services.pose_service import default_pose_service  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--add", nargs=2, metavar=("코드", "성공/장수"), help="이번에 뽑은 결과를 더합니다")
    parser.add_argument("--check", default="", help="A가 아닌 포즈에서 확인할 곳")
    args = parser.parse_args()
    if args.add:
        code, result = args.add
        try:
            ok, total = (int(n) for n in result.split("/"))
            record = add_result(code, ok, total, args.check)
        except ValueError as ex:
            print(f"기록하지 않았습니다: {ex}")
            return 1
        print(f"{code}: {record['ok']}/{record['total']}, 등급 {load_grades()[code]['grade']}")
    GRADE_DOC.write_text(grade_doc(default_pose_service.load_pose_db(engine="anima")), encoding="utf-8", newline="\n")
    print(f"저장: {GRADE_DOC}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
