"""
plepa_engine.services.pose_pack_selection
작품별 포즈 팩 작품의 포즈 표현식 해석.

팩 작품에서 쓸 수 있는 표현식: 코드(`012`), 목록(`001,005,012`), 범위(`001..020`), 전체(`all`), 그룹(`group:이름`).
애니마 2~3인 포즈는 코드(`P05`)로 직접 지정할 때만 고른다. `all`과 그룹에는 들어가지 않는다.
섹션 별칭(`a`·`emotions`·`h` 등)과 코어 포즈 세트 ID는 번호·섹션 규칙에 기대므로 오류로 막는다.
`stability: unstable` 포즈는 코드를 하나씩 직접 지정했거나 include_unstable이 켜졌을 때만 고른다.
"""

from __future__ import annotations

import re
from typing import Dict, List

from plepa_engine.models import PoseEntry
from plepa_engine.pipeline.pack_rules import is_pack_pose, pack_meta, pack_stability

GROUP_PREFIX = "group:"
_CODE_RE = re.compile(r"^\d{1,3}$")
_PAIR_CODE_RE = re.compile(r"^[Pp](\d{1,2})$")


def is_pack_db(db: Dict[str, PoseEntry]) -> bool:
    """포즈 목록이 팩에서 온 것인지 확인한다(팩 작품은 팩 포즈만 싣는다)."""
    return any(is_pack_pose(e) for e in db.values())


def pack_groups(db: Dict[str, PoseEntry]) -> List[str]:
    """팩에 쓰인 그룹 이름 목록(처음 나온 순서)."""
    seen: List[str] = []
    for entry in db.values():
        group = (pack_meta(entry) or {}).get("group") or ""
        if group and group not in seen:
            seen.append(group)
    return seen


def _selectable(entry: PoseEntry, include_unstable: bool) -> bool:
    return is_pack_pose(entry) and entry.is_active and (include_unstable or pack_stability(entry) != "unstable")


def _sorted(codes: List[str]) -> List[str]:
    return sorted(codes)


def _single(expr: str, db: Dict[str, PoseEntry]) -> List[str]:
    code = expr.zfill(3) if _CODE_RE.match(expr) else expr
    if code in db and db[code].is_active:
        return [code]
    raise ValueError(f"팩에 없는 포즈 코드입니다: {expr}")


def resolve_pack_expr(expr: str, db: Dict[str, PoseEntry], include_unstable: bool = False) -> List[str]:
    """팩 작품의 포즈 표현식을 코드 목록으로 해석한다."""
    expr = expr.strip()
    lower = expr.lower()
    if "," in expr:
        codes: List[str] = []
        for token in (t.strip() for t in expr.split(",") if t.strip()):
            for code in resolve_pack_expr(token, db, include_unstable):
                if code not in codes:
                    codes.append(code)
        return codes
    if lower == "all":
        return _sorted([c for c, e in db.items() if _selectable(e, include_unstable)])
    if lower.startswith(GROUP_PREFIX):
        name = expr[len(GROUP_PREFIX):].strip()
        members = [c for c, e in db.items() if (pack_meta(e) or {}).get("group") == name]
        if not members:
            raise ValueError(f"팩에 없는 그룹입니다: {name!r} (사용 가능: {', '.join(pack_groups(db)) or '없음'})")
        return _sorted([c for c in members if _selectable(db[c], include_unstable)])
    if ".." in expr:
        start_s, end_s = (p.strip() for p in expr.split("..", 1))
        if not (_CODE_RE.match(start_s) and _CODE_RE.match(end_s)):
            raise ValueError(f"팩 작품의 범위는 숫자 코드만 쓸 수 있습니다: {expr}")
        lo, hi = int(start_s), int(end_s)
        return _sorted([c for c, e in db.items() if c.isdigit() and lo <= int(c) <= hi and _selectable(e, include_unstable)])
    if _CODE_RE.match(expr):
        return _single(expr, db)
    pair = _PAIR_CODE_RE.match(expr)
    if pair:
        return _single(f"P{int(pair.group(1)):02d}", db)
    raise ValueError(
        f"팩 작품에서는 섹션 별칭이나 포즈 세트({expr!r})를 쓸 수 없습니다. "
        f"코드·목록·범위·all·group:이름, 2~3인 포즈 코드(P05)를 쓰세요 (그룹: {', '.join(pack_groups(db)) or '없음'})"
    )
