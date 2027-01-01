"""
plepa_gui.pages.gallery_parts.pose_picker
갤러리 하이브리드 필터용 포즈 다중 선택 피커 및 커스텀 프리셋 저장/불러오기 다이얼로그.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List

from nicegui import ui
from plepa_gui.pages.gallery_parts.data_helpers import pose_sort_key
from plepa_gui.pages.gallery_parts.pack_filters import ANIMA_CHIPS, pack_section_select_options
from plepa_gui.pages.gallery_parts.filter_logic import (
    matches_pose_search,
    resolve_pose_section_bucket,
)


def _render_preset_bar(
    state: Dict[str, Any],
    roster_scope: Dict[str, Any],
    on_apply_set: Callable[[str], None],
    on_apply_codes: Callable[[List[str]], None],
    dlg: Any,
    refresh_picker_cb: Callable[[], None],
) -> None:
    """기존 포즈 세트와 사용자 커스텀 프리셋 저장/불러오기 영역을 렌더링합니다."""
    set_options = roster_scope.get("set_options") or {}
    custom_presets: Dict[str, List[str]] = state.setdefault("custom_presets", {})

    with ui.column().classes("w-full gap-2 p-2.5 bg-slate-50 rounded-lg border border-slate-200"):
        ui.label("빠른 세트 & 커스텀 프리셋").classes("text-xs font-bold text-slate-700")
        with ui.row().classes("w-full items-center gap-1.5 flex-wrap"):
            for sid, slabel in set_options.items():
                if sid == "all":
                    continue
                ui.button(
                    slabel,
                    on_click=lambda s=sid: (on_apply_set(s), dlg.close()),
                ).props("outline dense size=xs color=indigo-7 no-caps").classes("bg-white px-2")

        with ui.row().classes("w-full items-center gap-2 flex-wrap pt-1 border-t border-slate-200"):
            for cname, ccodes in list(custom_presets.items()):
                with ui.row().classes("items-center gap-0.5 bg-indigo-50 border border-indigo-200 rounded-md px-1.5 py-0.5"):
                    ui.button(
                        f"★ {cname} ({len(ccodes)})",
                        on_click=lambda c=list(ccodes): (on_apply_codes(c), dlg.close()),
                    ).props("flat dense size=xs color=indigo-8 no-caps")
                    ui.button(
                        icon="close",
                        on_click=lambda n=cname: (custom_presets.pop(n, None), state["_save_persist"](), refresh_picker_cb()),
                    ).props("flat round dense size=xs color=grey-6")

            preset_name = ui.input(placeholder="새 프리셋 이름").props("dense outlined").classes("w-40 text-xs")

            def save_custom_preset() -> None:
                name = (preset_name.value or "").strip()
                target_codes = list(state.get("_picker_draft") or state.get("pinned_codes") or [])
                if not name or not target_codes:
                    ui.notify("프리셋 이름과 1개 이상의 선택 포즈가 필요합니다.", type="warning")
                    return
                custom_presets[name] = target_codes
                if callable(state.get("_save_persist")):
                    state["_save_persist"]()
                preset_name.value = ""
                refresh_picker_cb()
                ui.notify(f"프리셋 '{name}' ({len(target_codes)}종) 저장 완료", type="positive")

            ui.button("현재 선택 저장", icon="bookmark_add", on_click=save_custom_preset).props(
                "outline dense size=sm color=indigo-7 no-caps"
            )


def open_pose_picker_dialog(
    state: Dict[str, Any],
    roster_scope: Dict[str, Any],
    all_poses: Dict[str, Any],
    on_apply_codes: Callable[[List[str]], None],
    on_apply_set: Callable[[str], None],
) -> None:
    """개별 포즈를 다중 선택하고 커스텀 프리셋을 관리하는 피커 모달을 엽니다."""
    existing_set = set(roster_scope.get("existing_codes") or [])
    all_codes = sorted(all_poses.keys(), key=lambda c: pose_sort_key(c, all_poses))
    draft_selected = set(state.get("picked_codes") or [])
    state["_picker_draft"] = sorted(draft_selected, key=lambda c: pose_sort_key(c, all_poses))
    picker_state = {"q": "", "sec": "all"}

    with ui.dialog() as dlg, ui.card().classes("w-full max-w-3xl bg-white p-4 rounded-xl border border-slate-200"):
        with ui.row().classes("w-full items-center justify-between pb-2 border-b border-slate-200"):
            ui.label("포즈 다중 선택 & 커스텀 프리셋").classes("text-base font-extrabold text-slate-900")
            ui.button(icon="close", on_click=dlg.close).props("flat round dense color=grey-7")

        preset_box = ui.column().classes("w-full mt-2")

        def refresh_presets() -> None:
            preset_box.clear()
            with preset_box:
                _render_preset_bar(state, roster_scope, on_apply_set, on_apply_codes, dlg, refresh_presets)

        refresh_presets()

        with ui.row().classes("w-full items-center gap-2 mt-2 flex-wrap"):
            q_in = ui.input(placeholder="코드/이름 검색 (예: 020,088 또는 키스)").props("dense outlined clearable").classes("flex-1 min-w-[200px] text-xs")
            sec_sel = ui.select(
                options=pack_section_select_options(all_poses) or {"all": "전체 섹션", "emotions": "감정", "daily": "일상", "events": "이벤트", "romance": "로맨스", "adult": "성인", "extra": "테마", **dict(ANIMA_CHIPS)},
                value="all",
            ).props("dense outlined options-dense").classes("w-36 text-xs")
            count_lbl = ui.label(f"선택: {len(draft_selected)}종").classes("text-xs font-bold text-indigo-700")

        list_box = ui.scroll_area().classes("w-full h-72 border border-slate-200 rounded-lg p-2 mt-2 bg-slate-50")

        def rebuild_list() -> None:
            list_box.clear()
            filtered = [
                c for c in all_codes
                if (picker_state["sec"] == "all" or resolve_pose_section_bucket(c, all_poses.get(c)) == picker_state["sec"])
                and matches_pose_search(c, all_poses.get(c), picker_state["q"])
            ]
            with list_box:
                with ui.grid(columns=3).classes("w-full gap-1.5"):
                    for c in filtered[:180]:
                        p_obj = all_poses.get(c)
                        lbl = f"#{c} {p_obj.label if p_obj else ''}" + ("" if c in existing_set else " (미)")
                        cb = ui.checkbox(lbl, value=(c in draft_selected)).props("dense").classes("text-xs")

                        def _on_chk(e, code=c):
                            draft_selected.add(code) if e.value else draft_selected.discard(code)
                            state["_picker_draft"] = sorted(draft_selected, key=lambda x: pose_sort_key(x, all_poses))
                            count_lbl.set_text(f"선택: {len(draft_selected)}종")

                        cb.on_value_change(_on_chk)

        q_in.on_value_change(lambda e: (picker_state.update({"q": e.value or ""}), rebuild_list()))
        sec_sel.on_value_change(lambda e: (picker_state.update({"sec": e.value or "all"}), rebuild_list()))
        rebuild_list()

        with ui.row().classes("w-full justify-between items-center mt-3 pt-2 border-t border-slate-200"):
            ui.button(
                "선택 전체 해제",
                on_click=lambda: (draft_selected.clear(), state.update({"_picker_draft": []}), count_lbl.set_text("선택: 0종"), rebuild_list()),
            ).props("outline dense size=sm color=grey-7 no-caps")
            with ui.row().classes("gap-2"):
                ui.button("취소", on_click=dlg.close).props("flat dense size=sm color=grey-7 no-caps")
                ui.button(
                    "적용",
                    icon="check",
                    on_click=lambda: (on_apply_codes(sorted(draft_selected, key=lambda x: pose_sort_key(x, all_poses))), dlg.close()),
                ).props("unelevated dense size=sm color=indigo-7 text-color=white no-caps")
    dlg.open()
