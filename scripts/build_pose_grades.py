"""포즈 시험 기록(grades.json)으로 docs/애니마/포즈_등급표.md를 다시 만듭니다."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plepa_engine.anima_grades import GRADE_DOC, grade_doc  # noqa: E402
from plepa_engine.services.pose_service import default_pose_service  # noqa: E402

if __name__ == "__main__":
    GRADE_DOC.write_text(grade_doc(default_pose_service.load_pose_db(engine="anima")), encoding="utf-8", newline="\n")
    print(f"저장: {GRADE_DOC}")
