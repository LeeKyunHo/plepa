"""
plepa_gui.pages.pack_pose_choices
배치 생성 화면의 "포즈 세트" 선택지를 포즈 팩 작품에 맞게 바꾼다.

코어 포즈 세트(sample10 등)는 코어 번호 목록이라 팩 작품에서는 맞지 않는다.
팩 작품이면 선택지를 `all`과 `group:<이름>` 표현식으로 만들고, 생성 요청에는 이 표현식을 그대로 넘긴다
(불안정 포즈 제외·포함은 엔진의 표현식 해석과 `--include-unstable` 옵션이 처리한다).
"""

from __future__ import annotations

from typing import Dict, List, Optional

from plepa_engine.services.pose_pack_selection import is_pack_db, pack_groups, resolve_pack_expr
from plepa_engine.services.pose_packs import roster_has_pack
from plepa_engine.services.pose_service import default_pose_service

PACK_SET_HINT = "포즈 팩 작품은 코어 포즈 세트 대신 팩 그룹을 씁니다 (코드 직접 입력: 001,005 · 001..020 · all · group:이름)"


def pack_set_options(roster: Optional[str], include_unstable: bool = False) -> Optional[Dict[str, str]]:
    """팩 작품이면 {표현식: 표시 이름}, 아니면 None. 표시 개수는 불안정 포즈 포함 여부를 반영한다."""
    if not roster_has_pack(roster):
        return None
    try:
        db = default_pose_service.load_pose_db(engine="sdxl", roster=roster)
    except Exception:  # noqa: BLE001 - 팩이 깨져 있으면 선택지 없이 표현식 입력만 쓰게 한다
        return {}
    if not is_pack_db(db):
        return {}
    exprs = ["all"] + [f"group:{g}" for g in pack_groups(db)]
    out: Dict[str, str] = {}
    for expr in exprs:
        n = len(resolve_pack_expr(expr, db, include_unstable=include_unstable))
        total = len(resolve_pack_expr(expr, db, include_unstable=True))
        name = "전체" if expr == "all" else expr.split(":", 1)[1]
        skipped = "" if n == total else f", 불안정 {total - n}종 제외"
        out[expr] = f"{name} ({n}종{skipped})"
    return out


def generate_set_options(roster: Optional[str], include_unstable: bool, notify: bool) -> Dict[str, str]:
    """생성 화면 "포즈 세트" 선택지. 팩 작품이면 그룹 표현식(notify면 안내 알림), 아니면 코어 포즈 세트."""
    options = pack_set_options(roster, include_unstable)
    if options is None:
        return {s.id: f"{s.name} ({len(s.codes)}종)" for s in default_pose_service.load_pose_sets()}
    if notify:
        from nicegui import ui

        ui.notify(PACK_SET_HINT, type="info")
    return options


def block_core_set_on_pack(roster: Optional[str]) -> bool:
    """팩 작품에서 코어 표준 세트 버튼을 누르면 안내하고 True(막음)를 돌려준다."""
    if not roster_has_pack(roster):
        return False
    from nicegui import ui

    ui.notify(PACK_SET_HINT, type="warning")
    return True


def resolve_pack_set_codes(roster: Optional[str], expr: str, include_unstable: bool = False) -> List[str]:
    """팩 선택지 표현식을 코드 목록으로 해석한다(미리보기·배경 자동 매칭용)."""
    db = default_pose_service.load_pose_db(engine="sdxl", roster=roster)
    return default_pose_service.resolve_pose_codes(expr, db, roster=roster, include_unstable=include_unstable)
