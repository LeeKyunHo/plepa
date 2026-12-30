"""
plepa_gui.pages.anima_pose_view
애니마 포즈 화면: 묶음·등급·검색으로 찾고, 최종 문구를 보고, 시험 결과를 적습니다.

포즈 내용은 data/anima_poses의 파일에서 고칩니다. 화면은 볼 때마다 파일을 새로 읽으므로 포즈를 고치거나 더해도 이 코드는 그대로입니다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Dict, List

from nicegui import ui

from plepa_engine.anima_grades import GRADE_DOC, GRADES, add_result, grade_doc, load_grades, pose_stamps
from plepa_engine.anima_pairs import pair_meta
from plepa_engine.anima_preview import current_checkpoint, preview
from plepa_engine.anima_prompt_rules import check_pose
from plepa_engine.anima_worlds import load_worlds, world_of
from plepa_engine.models import CharacterConfig
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.pose_service import default_pose_service
from plepa_gui.components.doc_dialog import POSE_GUIDE, guide_button

GRADE_COLORS = {"A": "positive", "B": "info", "C": "warning", "X": "negative", "?": "grey-6"}
NO_GRADE = {"ok": 0, "total": 0, "grade": "?", "stale": False}


def pose_group(pose: Any) -> str:
    return "pair" if pair_meta(pose) else world_of(pose) or "general"


def group_options() -> Dict[str, str]:
    worlds = {world_id: world["label"] for world_id, world in load_worlds().items()}
    return {"all": "전체", "general": "1인 범용", **worlds, "pair": "2~3인"}


def load_poses() -> Dict[str, Any]:
    db = default_pose_service.load_pose_db(engine="anima")
    return {code: db[code] for code in pose_stamps()}


def filter_codes(poses: Dict[str, Any], grades: Dict[str, Any], group: str, grade: str, text: str) -> List[str]:
    """묶음, 등급, 검색어에 모두 맞는 코드. 검색은 코드, 이름, 어울리는 장면을 봅니다."""
    words = text.lower().split()
    return [
        code for code, pose in poses.items()
        if group in ("all", pose_group(pose))
        and grade in ("all", grades.get(code, NO_GRADE)["grade"])
        and all(word in f"{code} {pose.label} {pose.description}".lower() for word in words)
    ]


def source_file(pose: Any) -> str:
    group = pose_group(pose)
    return "data/anima_poses/" + {"pair": "poses.json", "general": "general.json"}.get(group, f"worlds/{group}.json")


def grade_text(item: Dict[str, Any]) -> str:
    name, count = GRADES[item["grade"]]
    if item["stale"]:
        return "시험한 뒤 포즈가 바뀌었습니다. 다시 뽑아 보고 결과를 적습니다."
    return f"{name} · 성공 {item['ok']}/{item['total']}장" + (f" · 캐릭터당 {count}장 뽑기" if count else "")


def _grade_badge(grade: str) -> None:
    ui.badge(grade, color=GRADE_COLORS[grade]).props("rounded").tooltip(GRADES[grade][0])


def _render_result_form(code: str, item: Dict[str, Any], on_saved: Callable[[], None]) -> None:
    """이번에 뽑아 본 결과를 grades.json에 더하고 등급표 문서를 다시 만듭니다."""
    with ui.expansion("시험 결과 더하기", icon="add_task").classes("w-full text-sm border border-slate-200 rounded-lg mb-3"):
        ui.label("이번에 뽑은 장수만 적습니다. 포즈가 그대로면 앞의 기록에 더하고, 바뀌었으면 새로 셉니다.").classes("text-xs text-slate-600")
        with ui.row().classes("w-full items-center gap-3 no-wrap"):
            ok = ui.number("성공", value=0, min=0, precision=0).props("outlined dense").classes("w-20")
            total = ui.number("뽑은 장수", value=0, min=0, precision=0).props("outlined dense").classes("w-28")
            check = ui.input("확인할 곳 (A가 아닐 때)", value=item.get("check", "")).props("outlined dense").classes("flex-1")

            def save() -> None:
                try:
                    if not total.value:
                        raise ValueError("뽑은 장수를 적습니다")
                    add_result(code, int(ok.value or 0), int(total.value), (check.value or "").strip())
                    GRADE_DOC.write_text(grade_doc(default_pose_service.load_pose_db(engine="anima")), encoding="utf-8", newline="\n")
                except (ValueError, OSError) as ex:
                    ui.notify(f"적지 못했습니다: {ex}", type="negative")
                    return
                ui.notify(f"{code} 결과를 적었습니다", type="positive")
                on_saved()

            ui.button("적기", icon="save", on_click=save).props("unelevated dense color=indigo-6 text-color=white")


def _render_guides(pose: Any) -> None:
    meta = pair_meta(pose)
    if not meta:
        return
    ui.label("깊이 가이드와 사람별 자리").classes("text-xs font-bold text-emerald-700 mt-3 mb-1")
    pictures = [("깊이", meta["depth"])] + [(slot["role"], slot["mask"]) for slot in meta["slots"]]
    with ui.row().classes("gap-3"):
        for title, name in pictures:
            path = Path(meta["dir"]) / name
            with ui.column().classes("gap-0 items-center"):
                if path.is_file():
                    ui.image(path).props("fit=contain").classes("w-28 h-36 bg-slate-100 rounded border border-slate-200")
                else:
                    ui.label("그림 없음").classes("w-28 h-36 text-xs text-rose-600")
                ui.label(title).classes("text-xs text-slate-600")


def _render_preview(pose: Any, roster: str) -> None:
    """고른 캐릭터로 실제 들어갈 최종 문구를 보여 줍니다."""
    chars = {schema.prefix: (schema, path) for _, schema, path in default_character_service.list_characters(roster=roster)}
    if not chars:
        ui.label("이 작품에는 캐릭터가 없어 최종 문구를 볼 수 없습니다.").classes("text-xs text-slate-500")
        return
    ui.label("최종 문구 미리 보기 (배경 프리셋 제외)").classes("text-xs font-bold text-emerald-700 mt-3 mb-1")
    picker = ui.select({key: f"{schema.name} ({key})" for key, (schema, _) in chars.items()}, value=next(iter(chars)), multiple=False)
    picker.props("outlined dense options-dense").classes("w-64 text-xs mb-2")
    box = ui.column().classes("w-full gap-2")

    def show() -> None:
        box.clear()
        order = [picker.value, *(key for key in chars if key != picker.value)]
        cast = [CharacterConfig.from_dict(chars[key][0].model_dump(), file_path=chars[key][1]) for key in order]
        need = len((pair_meta(pose) or {}).get("slots", [])) or 1
        with box:
            try:
                shown = preview(cast[0], pose, current_checkpoint())
            except ValueError:
                try:
                    shown = preview(cast[0], pose, current_checkpoint(), cast[1:need])
                except ValueError as ex:
                    ui.label(str(ex)).classes("text-xs text-amber-700")
                    return
            for title, text in (("긍정", shown.positive), ("부정", shown.negative), *shown.regions):
                ui.textarea(title, value=text).props("readonly outlined autogrow").classes("w-full font-mono text-xs")

    picker.on_value_change(show)
    show()


def _render_detail(card: Any, code: str, pose: Any, item: Dict[str, Any], roster: str, on_saved: Callable[[], None]) -> None:
    card.clear()
    with card:
        with ui.row().classes("w-full items-center gap-3 mb-1"):
            _grade_badge(item["grade"])
            ui.label(f"{code} {pose.label}").classes("text-xl font-bold text-slate-900")
        ui.label(grade_text(item)).classes("text-sm text-slate-700")
        if item.get("check"):
            ui.label(f"확인할 곳: {item['check']}").classes("text-sm text-amber-700")
        if pose.description:
            ui.label(pose.description).classes("text-sm text-slate-600")
        ui.label(f"고칠 파일: {source_file(pose)}").classes("text-xs text-slate-500 font-mono mb-3")
        for note in check_pose(pose):
            ui.label(f"⚠️ {note}").classes("text-xs text-amber-700")
        _render_result_form(code, item, on_saved)
        ui.label("포즈 문구").classes("text-xs font-bold text-emerald-700 mb-1")
        ui.textarea(value=pose.prompt).props("readonly outlined autogrow").classes("w-full font-mono text-xs")
        _render_guides(pose)
        _render_preview(pose, roster)


def render_anima_poses(roster: str) -> None:
    """애니마 포즈 화면 본문(헤더는 호출하는 쪽에서 그립니다)."""
    state: Dict[str, Any] = {"group": "all", "grade": "all", "text": "", "code": None}
    grade_names = {"all": "모든 등급", **{letter: f"{letter} {name}" for letter, (name, _) in GRADES.items()}}

    with ui.row().classes("w-full max-w-7xl mx-auto px-6 pb-6 gap-6 items-start"):
        with ui.card().classes("w-[420px] bg-white border border-slate-200 p-4 rounded-xl shadow-lg"):
            with ui.row().classes("w-full justify-between items-center"):
                ui.label("🧘 애니마 포즈").classes("text-lg font-bold text-slate-900")
                guide_button("포즈 제작법", POSE_GUIDE)
            with ui.row().classes("w-full gap-2 no-wrap"):
                ui.select(group_options(), value="all", label="묶음", on_change=lambda e: change(group=e.value)).props("outlined dense options-dense").classes("flex-1")
                ui.select(grade_names, value="all", label="등급", on_change=lambda e: change(grade=e.value)).props("outlined dense options-dense").classes("flex-1")
            ui.input("코드, 이름, 장면으로 찾기 (예: 위로)", on_change=lambda e: change(text=e.value or "")).props("outlined dense clearable").classes("w-full")
            count = ui.label().classes("text-xs text-slate-500")
            items = ui.column().classes("w-full gap-1 max-h-[620px] overflow-y-auto pr-1")
        detail = ui.card().classes("flex-1 bg-white border border-slate-200 p-6 rounded-xl shadow-lg min-h-[600px]")

    def refresh() -> None:
        poses, grades = load_poses(), load_grades()
        codes = filter_codes(poses, grades, state["group"], state["grade"], state["text"])
        if state["code"] not in codes:
            state["code"] = codes[0] if codes else None
        count.set_text(f"{len(poses)}개 가운데 {len(codes)}개")
        items.clear()
        with items:
            for code in codes:
                color = "bg-indigo-50 border-indigo-300" if code == state["code"] else "bg-slate-50 border-transparent hover:bg-slate-100"
                with ui.row().classes(f"w-full p-2 rounded-lg cursor-pointer border items-center gap-2 no-wrap {color}").on(
                    "click", lambda c=code: change(code=c)
                ):
                    _grade_badge(grades.get(code, NO_GRADE)["grade"])
                    ui.label(f"{code} {poses[code].label}").classes("text-sm font-bold")
        if state["code"]:
            _render_detail(detail, state["code"], poses[state["code"]], grades.get(state["code"], NO_GRADE), roster, refresh)
        else:
            detail.clear()
            with detail:
                ui.label("조건에 맞는 포즈가 없습니다.").classes("text-sm text-slate-500")

    def change(**values: Any) -> None:
        state.update(values)
        refresh()

    refresh()
