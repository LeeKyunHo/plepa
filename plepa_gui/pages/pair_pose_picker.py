"""
plepa_gui.pages.pair_pose_picker
배치 생성 화면의 애니마 전용 포즈(등급, 1인 범용, 세계관, 2~3인) 선택 상자. 고른 포즈를 "코드 직접 입력" 표현식으로 넘긴다.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List

from nicegui import ui

from plepa_engine.anima_grades import GRADES, load_grades
from plepa_engine.anima_pairs import load_pair_entries, pair_meta
from plepa_engine.anima_solo import load_general_entries
from plepa_engine.anima_worlds import WORLD_SECTION, load_world_entries, load_worlds, world_of
from plepa_engine.services.pose_packs import roster_has_pack

_STATUS_MARK = {"check": " ⚠️", "untested": " ❔"}


PACK_PICKER_REASON = "포즈 팩 작품이라 범용·세계관 포즈는 쓸 수 없어 숨겼습니다. 이 작품의 팩 포즈와 2~3인 포즈(P)만 만들 수 있습니다."


def grade_options(pairs_only: bool = False) -> Dict[str, str]:
    """{등급-종류: 표시 이름}. 뽑을 수 있는 등급(A~C) 가운데 포즈가 있는 것만 보여 줍니다. 팩 작품은 2~3인만 보여 줍니다."""
    options: Dict[str, str] = {}
    for letter in "ABC":
        name, count = GRADES[letter]
        for kind, title in (("solo", "1인"), ("pairs", "2~3인")):
            if pairs_only and kind != "pairs":
                continue
            codes = codes_of_grade(f"{letter}-{kind}")
            if codes:
                options[f"{letter}-{kind}"] = f"{letter} {name} · {title} {len(codes)}개 (캐릭터당 {count}장 권장)"
    return options


def codes_of_grade(key: str) -> List[str]:
    letter, _, kind = key.partition("-")
    return [c for c, item in load_grades().items() if item["grade"] == letter and c.startswith("P") == (kind == "pairs")]


def pair_pose_options() -> Dict[str, str]:
    """{코드: 표시 이름}. ⚠️는 결과 확인이 필요한 포즈, ❔는 아직 확인하지 않은 포즈."""
    options: Dict[str, str] = {}
    for code, pose in load_pair_entries().items():
        meta = pair_meta(pose)
        options[code] = f"{code} {pose.label} ({len(meta['slots'])}인){_STATUS_MARK.get(meta['status'], '')}"
    return options


def general_pose_options() -> Dict[str, str]:
    """{코드: 표시 이름}. 이름 뒤에 어울리는 장면을 붙여 고르기 쉽게 한다."""
    return {code: f"{code} {pose.label} - {', '.join(pose.flags['scenes'])}" for code, pose in load_general_entries().items()}


def world_pose_options(world_id: str) -> Dict[str, str]:
    """{코드: 표시 이름}. 고른 세계관의 전용 포즈를 먼저, 그 세계관으로 옮긴 범용 포즈를 뒤에 둔다."""
    poses = [(c, p) for c, p in load_world_entries().items() if world_of(p) == world_id]
    poses.sort(key=lambda item: item[1].section != WORLD_SECTION)
    return {c: f"{'★ ' if p.section == WORLD_SECTION else ''}{c} {p.label} - {', '.join(p.flags['scenes'])}" for c, p in poses}


def render_anima_pose_pickers(state: Dict[str, Any], widgets: Dict[str, Any], on_mode_changed: Callable[[str], None]) -> None:
    """등급, 범용, 세계관, 2~3인 포즈를 고르는 상자를 그린다. 모든 상자에서 고른 코드를 합쳐 직접 입력 칸에 넣는다.

    작품을 바꾼 뒤에는 widgets["sync_pose_pickers"]()를 불러 팩 작품에서 쓸 수 없는 상자를 숨긴다."""
    chosen: Dict[str, List[str]] = {"grade": [], "general": [], "world": [], "pair": []}
    filled = {"expr": ""}

    def _changed(kind: str, codes: List[str]) -> None:
        chosen[kind] = [c for key in sorted(codes) for c in codes_of_grade(key)] if kind == "grade" else sorted(codes)
        merged = list(dict.fromkeys(code for group in chosen.values() for code in group))
        before, filled["expr"] = filled["expr"], ",".join(merged)
        if not merged and state["custom_pose_expr"] != before:
            return  # 직접 적은 내용은 지우지 않습니다
        state["custom_pose_expr"] = filled["expr"]
        widgets["mode_set_btn"].value = "코드 직접 입력"
        on_mode_changed("코드 직접 입력")

    def _picker(kind: str, label: str, options: Dict[str, str], tip: str) -> Any:
        box = ui.select(
            options=options, multiple=True, label=label, on_change=lambda e: _changed(kind, list(e.value or [])),
        ).props("dense outlined options-dense use-chips clearable").classes("w-full text-xs mb-2 max-h-40 overflow-y-auto")
        box.tooltip(tip)
        return box

    reason = ui.label(PACK_PICKER_REASON).classes("w-full text-[11px] text-amber-800 bg-amber-50 border border-amber-300 rounded p-2 mb-2")
    grades = grade_options()
    grade_box = None
    if grades:
        grade_box = _picker("grade", "🏅 등급으로 한꺼번에 고르기", grades,
                "시험에서 잘 나온 순서입니다. 한 번 실행하면 포즈마다 1장이므로 B와 C는 여러 번 뽑아 고릅니다.")
    general = general_pose_options()
    with ui.column().classes("w-full gap-0") as solo_area:
        general_row = ui.row().classes("w-full items-center gap-2 no-wrap")
    with general_row:
        box = _picker("general", "🎭 범용 포즈 고르기 (1인)", general, "여러 채팅 장면에 돌려 쓰는 1인 표정과 동작입니다.")
        ui.button("전체", on_click=lambda: box.set_value(list(general))).props("flat dense size=sm").tooltip("범용 포즈 전체 선택")
    worlds = {world_id: world["label"] for world_id, world in load_worlds().items()}
    pose_box = world_box = None
    if worlds:
        with solo_area, ui.row().classes("w-full items-start gap-2 no-wrap"):
            world_box = ui.select(options=worlds, label="🗺️ 세계관", clearable=True).props("dense outlined").classes("w-32 text-xs")
            pose_box = _picker("world", "세계관 포즈 고르기 (★ 전용)", {}, "★은 그 세계관 전용 포즈이고, 나머지는 범용 포즈를 그 세계관 배경으로 옮긴 것입니다.")
        world_box.on_value_change(lambda e: pose_box.set_options(world_pose_options(e.value) if e.value else {}, value=[]))
    _picker("pair", "👥 2~3인 포즈 고르기", pair_pose_options(),
            "함께 나올 캐릭터는 아래 '다인 포즈 페어 캐릭터'에 적습니다. 비우면 남자 자리에 기본 상대역이 들어갑니다.")

    def sync() -> None:
        is_pack = roster_has_pack(state["roster"])
        reason.set_visibility(is_pack)
        solo_area.set_visibility(not is_pack)
        if is_pack:
            box.set_value([])
            if world_box is not None:
                world_box.set_value(None)
        if grade_box is not None:
            options = grade_options(pairs_only=is_pack)
            grade_box.set_options(options, value=[v for v in grade_box.value or [] if v in options])

    widgets["sync_pose_pickers"] = sync
    sync()
