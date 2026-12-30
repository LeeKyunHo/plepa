"""
plepa_gui.components.prompt_inspector
최종 프롬프트 조립 결과, 탈의 판정 및 린터 경고 실시간 검사기 컴포넌트.
"""

from __future__ import annotations

from nicegui import ui
from plepa_engine.anima_preview import current_checkpoint, preview
from plepa_engine.models import CharacterConfig, PoseEntry
from plepa_engine.prompt_builder import assemble_sdxl_prompt
from plepa_engine.services.background_service import default_background_service


def open_prompt_inspector_dialog(char_config: CharacterConfig, pose_entry: PoseEntry, bg_prompt: str = "") -> None:
    """프롬프트 인스펙터 모달 다이얼로그 열기 (SDXL 문구. 애니마 최종 문구는 접힌 칸에 함께 보여 줌)."""
    with ui.dialog() as dialog, ui.card().classes("w-full max-w-4xl p-6 bg-white text-slate-900 border border-slate-300"):
        with ui.row().classes("w-full justify-between items-center mb-4"):
            with ui.column().classes("gap-0"):
                ui.label(f"🔍 프롬프트 인스펙터: {char_config.name} ({char_config.prefix}) x #{pose_entry.code} {pose_entry.label}").classes("text-lg font-bold text-indigo-700")
                ui.label(f"섹션: {pose_entry.section} | 설명: {pose_entry.description}").classes("text-xs text-slate-600")
            ui.button(icon="close", on_click=dialog.close).props("flat round dense color=grey-7")

        # SDXL 조립 실행
        sdxl_pos, sdxl_neg, sdxl_nude = assemble_sdxl_prompt(char_config, pose_entry, bg_prompt=bg_prompt)

        # 린터 경고 수집
        warnings = []
        if bg_prompt:
            warnings.extend(default_background_service.lint_prompt(bg_prompt))

        # SDXL 프롬프트 뷰어
        with ui.column().classes("w-full bg-slate-100 text-slate-800 p-4 rounded-lg mt-2 gap-3"):
            with ui.row().classes("items-center gap-4"):
                ui.badge(f"탈의 판정: {'나체 (Nude)' if sdxl_nude else '착의 (Clothed)'}", color="negative" if sdxl_nude else "info").props("rounded")
                ui.label(f"Positive: {len(sdxl_pos)}자 | Negative: {len(sdxl_neg)}자").classes("text-xs text-slate-600")

            ui.label("Positive Prompt (Danbooru 태그 + BREAK 구조):").classes("text-xs font-semibold text-emerald-700")
            ui.textarea(value=sdxl_pos).props("readonly outlined autogrow rows=4").classes("w-full bg-white font-mono text-xs text-slate-800")

            ui.label("Negative Prompt:").classes("text-xs font-semibold text-rose-600")
            ui.textarea(value=sdxl_neg).props("readonly outlined autogrow rows=3").classes("w-full bg-white font-mono text-xs text-slate-800")

        with ui.expansion("애니마로 뽑을 때의 최종 문구", icon="auto_awesome").classes("w-full mt-3 border border-slate-200 rounded"):
            try:
                shown = preview(char_config, pose_entry, current_checkpoint())
                for title, text in (("긍정", shown.positive), ("부정", shown.negative)):
                    ui.textarea(title, value=text).props("readonly outlined autogrow").classes("w-full font-mono text-xs")
            except ValueError as ex:
                ui.label(str(ex)).classes("text-xs text-amber-700")

        if warnings:
            with ui.column().classes("w-full mt-3 p-3 bg-amber-50 border border-amber-300 rounded"):
                ui.label("⚠️ 프롬프트 린터 경고").classes("text-xs font-bold text-indigo-700")
                for w in warnings:
                    ui.label(f"• {w}").classes("text-xs text-amber-800")


        with ui.row().classes("w-full justify-end mt-4"):
            ui.button("닫기", on_click=dialog.close).props("outline color=grey-8")

    dialog.open()
