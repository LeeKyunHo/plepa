"""
plepa_engine.anima_grades
애니마 포즈의 성공 기록에서 등급을 계산하고, `grade:A` 같은 표현식을 포즈 코드로 풉니다.

기록은 data/anima_poses/grades.json에 {코드: {ok, total, check}}로 둡니다. 등급은 저장하지 않고 매번 계산합니다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional

from plepa_engine.config import DATA_DIR

GRADE_FILE = DATA_DIR / "anima_poses" / "grades.json"
# 등급: (이름, 한 캐릭터당 뽑을 장수)
GRADES: Dict[str, tuple] = {
    "A": ("바로 사용", 1), "B": ("한 번 확인", 2), "C": ("여러 번 뽑기", 4), "X": ("제외", 0), "?": ("시험 부족", 2),
}
MIN_TRIALS = 3
MIN_PAIR_TRIALS = 7  # 2인은 옷과 몸이 섞이기 쉬워 A를 더 엄격하게 줍니다
GRADE_DOC = DATA_DIR.parent / "docs" / "애니마" / "포즈_등급표.md"
_KINDS = {"solo": ("general_poses", "world_poses"), "pairs": ("pair_poses",)}


def grade_of(ok: int, total: int, code: str = "") -> str:
    """성공 수로 등급을 정합니다. 3장 미만은 모두 성공해도 등급을 주지 않습니다."""
    if total < MIN_TRIALS:
        return "?"
    if ok == total:
        return "B" if code.startswith("P") and total < MIN_PAIR_TRIALS else "A"
    rate = ok / total
    return "B" if rate >= 0.6 else "C" if rate >= 0.3 else "X"


def load_grades(path: Path = GRADE_FILE) -> Dict[str, Dict[str, Any]]:
    """{코드: 기록 + grade}로 읽습니다. 자료가 없으면 빈 목록입니다."""
    path = Path(path)
    if not path.is_file():
        return {}
    records = json.loads(path.read_text(encoding="utf-8"))["poses"]
    return {code: {**item, "grade": grade_of(item["ok"], item["total"], code)} for code, item in records.items()}


def resolve_grade_expr(expr: str, db: Mapping[str, Any], path: Path = GRADE_FILE) -> Optional[List[str]]:
    """`grade:A`, `grade:A-solo`, `grade:A-pairs`를 코드 목록으로 풉니다. 등급 표현식이 아니면 None입니다."""
    if "," in expr or not expr.lower().startswith("grade:"):
        return None
    letter, _, kind = expr[len("grade:"):].strip().partition("-")
    letter, kind = letter.upper(), kind.lower()
    if letter not in ("A", "B", "C") or (kind and kind not in _KINDS):
        raise ValueError(f"등급 표현식은 grade:A, grade:B-solo, grade:A-pairs처럼 적습니다: {expr}")
    sections: Iterable[str] = _KINDS[kind] if kind else sum(_KINDS.values(), ())
    codes = [
        code for code, item in load_grades(path).items()
        if item["grade"] == letter and code in db and db[code].section in sections
    ]
    if not codes:
        raise ValueError(f"해당 등급의 포즈가 없습니다: {expr} (애니마 엔진에서만 쓸 수 있습니다)")
    return codes


def grade_doc(db: Mapping[str, Any], path: Path = GRADE_FILE) -> str:
    """기록으로 docs/애니마/포즈_등급표.md의 내용을 만듭니다. 문서는 손으로 고치지 않습니다."""
    grades = load_grades(path)
    lines = [
        "# 포즈 등급표 (애니마 Nova)", "",
        "여러 캐릭터를 한꺼번에 뽑을 때 포즈를 고르는 표입니다. `python scripts/build_pose_grades.py`가 "
        "`data/anima_poses/grades.json`으로 만들므로 직접 고치지 않습니다.", "",
        "| 등급 | 뜻 | 캐릭터당 장수 | 1인 | 2~3인 | 한꺼번에 뽑기 |", "|---|---|---|---|---|---|",
    ]
    for letter, (name, count) in GRADES.items():
        pairs = sum(1 for c, g in grades.items() if g["grade"] == letter and c.startswith("P"))
        solo = sum(1 for g in grades.values() if g["grade"] == letter) - pairs
        command = f"`-p grade:{letter}`" if letter in "ABC" else "-"
        lines.append(f"| {letter} | {name} | {count or '-'} | {solo} | {pairs} | {command} |")
    lines += [
        "", "- 1인만은 `grade:A-solo`, 2~3인만은 `grade:A-pairs`로 고릅니다.",
        "- 1인 A의 대부분은 캐릭터 3명, 각 1장의 결과입니다. 새 캐릭터는 A에서 3장을 먼저 뽑아 얼굴과 옷을 확인합니다.",
        "- 2~3인은 옷이 바뀐 장도 실패로 세고, 7장 이상 모두 성공해야 A입니다.",
        "- 실패한 장은 [`양산_수정_카드.md`](양산_수정_카드.md)로 고칩니다.",
    ]
    for letter, (name, _) in GRADES.items():
        rows = [(c, g) for c, g in grades.items() if g["grade"] == letter]
        if not rows:
            continue
        lines += ["", f"## {letter}. {name}", ""]
        if letter == "A":
            lines.append(", ".join(f"`{c}` {db[c].label}" for c, _ in rows))
            continue
        lines += ["| 포즈 | 성공 | 확인할 곳 |", "|---|---|---|"]
        lines += [f"| `{c}` {db[c].label} | {g['ok']}/{g['total']} | {g['check']} |" for c, g in rows]
    return "\n".join(lines) + "\n"
