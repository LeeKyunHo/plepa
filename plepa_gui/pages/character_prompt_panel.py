"""
plepa_gui.pages.character_prompt_panel
캐릭터 화면의 애니마 문구 칸: 문구 입력, 피할 말 점검, 외형 칸으로 문구 만들기, 최종 문구 보기.

저장하는 칸 이름(`sdxl_positive`)은 SDXL 판과 캐릭터 파일을 함께 쓰기 위해 그대로 둡니다.
"""

from __future__ import annotations

from typing import Any, Callable, Dict

from nicegui import ui

from plepa_engine.anima_prompt_rules import build_character_prompt, character_text, check_character_text
from plepa_engine.anima_preview import current_checkpoint, preview
from plepa_engine.models import CharacterConfig
from plepa_engine.services.pose_service import default_pose_service
from plepa_gui.components.doc_dialog import CHARACTER_GUIDE, guide_button

SAMPLE_POSES = ("U21", "U01", "U23")  # 옷과 몸매, 얼굴, 손


def used_text(fields: Dict[str, Any]) -> str:
    return character_text(fields["sdxl_positive"], fields["face_and_hair"], fields["physique"], fields["outfit"])


def _open_preview(fields: Dict[str, Any], build_schema: Callable[[], Any]) -> None:
    try:
        char = CharacterConfig.from_dict(build_schema().model_dump())
        db = default_pose_service.load_pose_db(engine="anima")
        code = next(c for c in SAMPLE_POSES if c in db)
        shown = preview(char, db[code], current_checkpoint())
    except Exception as ex:
        ui.notify(f"문구를 만들지 못했습니다: {ex}", type="negative")
        return
    with ui.dialog() as dialog, ui.card().classes("w-full p-6 bg-white").style("max-width: 56rem"):
        ui.label(f"최종 문구: {fields['name']} × {code} {db[code].label}").classes("text-lg font-bold text-indigo-700")
        ui.label("지금 화면의 값으로 만든 문구입니다. 아직 저장하지 않은 내용도 들어 있습니다.").classes("text-xs text-slate-600")
        for title, text in (("긍정", shown.positive), ("부정", shown.negative)):
            ui.textarea(title, value=text).props("readonly outlined autogrow").classes("w-full font-mono text-xs")
        ui.button("닫기", on_click=dialog.close).props("outline color=grey-8").classes("self-end")
    dialog.on("hide", dialog.delete)
    dialog.open()


def render_prompt_panel(fields: Dict[str, Any], build_schema: Callable[[], Any]) -> Callable[[], None]:
    """문구 칸과 점검 결과를 그립니다. 외형 칸이 바뀌었을 때 부를 새로고침 함수를 돌려줍니다."""
    with ui.row().classes("w-full items-center justify-between mt-4 mb-1"):
        ui.label("✍️ 그림에 들어가는 문구 (sdxl_positive)").classes("text-sm font-bold text-indigo-700")
        with ui.row().classes("gap-1"):
            guide_button("캐릭터 조립법", CHARACTER_GUIDE)
            ui.button("최종 문구 보기", icon="search", on_click=lambda: _open_preview(fields, build_schema)).props("flat dense size=sm color=info")
            ui.button("외형 칸으로 만들기", icon="auto_fix_high", on_click=lambda: rebuild()).props("outline dense size=sm color=indigo-6").tooltip(
                "위의 세 칸을 정해진 순서로 이어 이 칸을 새로 채웁니다. 저장을 눌러야 파일에 적힙니다."
            )
    box = ui.textarea(value=fields["sdxl_positive"], on_change=lambda e: changed(e.value)).props("outlined autogrow rows=3").classes("w-full")
    status = ui.label().classes("text-xs mt-1")
    notes = ui.column().classes("w-full gap-0")

    def refresh() -> None:
        filled = bool((fields["sdxl_positive"] or "").strip())
        status.set_text(
            "1인 기본 옷 그림에는 이 칸만 들어갑니다. 위의 외형 칸을 고쳤으면 이 칸도 고치거나 '외형 칸으로 만들기'를 누릅니다."
            if filled else "비어 있어 위의 외형 칸이 순서대로 들어갑니다."
        )
        notes.clear()
        with notes:
            for note in check_character_text(used_text(fields), fields["gender"]):
                ui.label(f"⚠️ {note}").classes("text-xs text-amber-700")

    def changed(value: Any) -> None:
        fields["sdxl_positive"] = value or ""
        refresh()

    def rebuild() -> None:
        box.set_value(build_character_prompt(fields["gender"], fields["face_and_hair"], fields["physique"], fields["outfit"]))

    refresh()
    return refresh
