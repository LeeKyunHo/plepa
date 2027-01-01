"""
plepa_gui.pages.settings
플에파 전역 환경 설정(ComfyUI, 애니마 모델, 해상도, 스텝, 업스케일러 등) 편집 및 저장 페이지.
"""

from __future__ import annotations

from typing import Any, Dict, List

from nicegui import ui
from plepa_engine.anima import is_anima_checkpoint
from plepa_engine.anima_profiles import DEFAULT, profile_for
from plepa_engine.comfy_client import ComfyClient
from plepa_engine.config import (
    COMFY_HOST,
    DEFAULT_ROSTER,
)
from plepa_engine.services.config_service import DEFAULT_CONFIG, default_config_service
from plepa_engine.services.generation_options import GENERATION_OPTION_SPECS
from plepa_gui.components.header import get_available_rosters, render_header


def _get_select_options(discovered: list, current_val: str) -> List[str]:
    opts = list(discovered)
    if current_val and current_val not in opts:
        opts.insert(0, current_val)
    return opts


def _resolve_roster_options(form: Dict[str, Any], rosters: List[str]) -> List[str]:
    """저장된 기본 로스터가 legacy 등으로 목록에서 빠졌어도 선택지에 포함합니다 (ui.select 값 불일치 500 방지)."""
    form["default_roster"] = form.get("default_roster") or DEFAULT_ROSTER
    return _get_select_options(rosters, form["default_roster"])


def _render_runtime_section(form: Dict[str, Any], available_rosters: List[str]) -> None:
    """1. 기본 런타임 및 ComfyUI 호스트 섹션을 렌더링합니다."""
    ui.label("🌐 시스템 및 ComfyUI 기본 연결").classes("text-sm font-bold text-indigo-700 mb-2")
    with ui.row().classes("w-full gap-4 mb-4"):
        ui.input(
            "ComfyUI 호스트 주소 (기본: 127.0.0.1:8188)",
            value=form.get("comfy_host", "127.0.0.1:8188"),
            on_change=lambda e: form.update({"comfy_host": e.value}),
        ).props("outlined dense").classes("flex-1")

        ui.select(
            options=available_rosters,
            value=form["default_roster"],
            label="기본 로스터",
            on_change=lambda e: form.update({"default_roster": e.value}),
        ).props("outlined dense options-dense").classes("w-40")


def _render_anima_section(form: Dict[str, Any], ckpt_options: List[str]) -> None:
    """2. 애니마 모델 설정 섹션을 렌더링합니다."""
    ui.label("🌸 애니마 모델 설정").classes("text-sm font-bold text-pink-700 mt-4 mb-2")
    best = profile_for(form["anima_ckpt"])
    ui.label(
        f"기본값(샘플러 {DEFAULT.sampler}, 스케줄러 {DEFAULT.scheduler} 등)을 그대로 두면 모델별 권장값을 씁니다. "
        f"지금 모델의 권장값: {best.steps}스텝, CFG {best.cfg}, {best.sampler} / {best.scheduler}"
    ).classes("text-xs text-slate-600 mb-2")
    with ui.column().classes("w-full gap-3 p-4 bg-slate-50 rounded-xl border border-slate-200 mb-4"):
        ui.select(
            options=ckpt_options,
            value=form["anima_ckpt"],
            label="애니마 체크포인트 모델 선택 (models/checkpoints)",
            on_change=lambda e: form.update({"anima_ckpt": e.value}),
        ).props("outlined dense options-dense use-input new-value-mode=add-unique").classes("w-full")
        numbers = (
            ("anima_width", "기본 가로 해상도 (width)", int, 1),
            ("anima_height", "기본 세로 해상도 (height)", int, 1),
            ("anima_steps", "샘플링 스텝 수 (steps)", int, 1),
            ("anima_cfg", "CFG 스케일 (cfg)", float, 0.1),
        )
        with ui.row().classes("w-full gap-4"):
            for key, label, caster, step in numbers:
                ui.number(
                    label, value=form[key], step=step,
                    on_change=lambda e, k=key, c=caster: form.update(
                        {k: c(e.value) if e.value is not None else DEFAULT_CONFIG[k]}
                    ),
                ).props("outlined dense").classes("flex-1")
        with ui.row().classes("w-full gap-4 no-wrap"):
            for key, label in (("anima_sampler", "샘플러 (sampler)"), ("anima_scheduler", "스케줄러 (scheduler)")):
                ui.input(
                    label, value=form[key], on_change=lambda e, k=key: form.update({k: e.value})
                ).props("outlined dense").classes("flex-1")


def _render_censor_section(form: Dict[str, Any]) -> None:
    """4. 자동 남성기 검열 기본값 섹션을 렌더링합니다."""
    ui.label("🛡️ 자동 남성기 검열 기본값 (CPU 기본)").classes("text-sm font-bold text-indigo-700 mt-4 mb-2")
    spec_map = {s["field"]: s for s in GENERATION_OPTION_SPECS}
    style_choices = (spec_map.get("censor_style") or {}).get("choices") or {"white_silhouette": "화이트 실루엣"}
    with ui.row().classes("w-full gap-4 items-center p-4 bg-slate-50 rounded-xl border border-slate-200 mb-2"):
        ui.select(
            options=style_choices,
            value=form.get("censor_style", "white_silhouette"),
            label="기본 검열 스타일",
            on_change=lambda e: form.update({"censor_style": e.value}),
        ).props("outlined dense options-dense").classes("w-56")
        ui.input(
            "기본 검열 대상 (쉼표 구분)",
            value=form.get("censor_targets", "penis"),
            on_change=lambda e: form.update({"censor_targets": e.value}),
        ).props("outlined dense").classes("flex-1")
        ui.checkbox(
            "엄격 검열 리롤 (성기 미탐지 시 자동 리롤)",
            value=bool(form.get("strict_censor_qc", False)),
            on_change=lambda e: form.update({"strict_censor_qc": bool(e.value)}),
        ).props("dense")


def _render_upscaler_section(form: Dict[str, Any], upscaler_options: List[str]) -> None:
    """3. 업스케일러 섹션을 렌더링합니다."""
    ui.label("✨ 업스케일러").classes("text-sm font-bold text-indigo-700 mt-4 mb-2")
    with ui.row().classes("w-full gap-4 mb-4"):
        if upscaler_options:
            ui.select(
                options=upscaler_options,
                value=form.get("upscaler", "4x-UltraSharp.pth"),
                label="4x 업스케일러 모델 선택 (models/upscale_models)",
                on_change=lambda e: form.update({"upscaler": e.value}),
            ).props("outlined dense options-dense use-input new-value-mode=add-unique").classes("w-full")
        else:
            ui.input(
                "4x 업스케일러 모델명 (ComfyUI models/upscale_models)",
                value=form.get("upscaler", "4x-UltraSharp.pth"),
                on_change=lambda e: form.update({"upscaler": e.value}),
            ).props("outlined dense").classes("w-full")


def render_settings_page() -> None:
    """환경 설정 페이지 렌더링."""
    render_header("/settings")

    config = default_config_service.get_config()
    discovered_models = ComfyClient(host=config.get("comfy_host", COMFY_HOST)).get_available_models()
    form = dict(config)
    available_rosters = _resolve_roster_options(form, get_available_rosters())

    anima_options = _get_select_options(
        [c for c in discovered_models.get("checkpoints", []) if is_anima_checkpoint(c)], form["anima_ckpt"]
    )
    upscaler_options = _get_select_options(discovered_models.get("upscalers", []), form.get("upscaler", "4x-UltraSharp.pth"))

    def save_settings() -> None:
        try:
            default_config_service.save_config(form)
            ui.notify("환경 설정이 안전하게 저장되었으며 런타임에 즉시 반영되었습니다!", type="positive")
        except Exception as ex:
            ui.notify(f"저장 실패: {ex}", type="negative")

    def reset_to_defaults() -> None:
        try:
            default_config_service.save_config(DEFAULT_CONFIG)
            ui.notify("기본 설정값으로 복원되었습니다. 페이지를 새로고침합니다.", type="info")
            ui.navigate.to("/settings")
        except Exception as ex:
            ui.notify(f"초기화 실패: {ex}", type="negative")

    with ui.column().classes("w-full max-w-5xl mx-auto p-6 gap-6"):
        with ui.card().classes("w-full bg-white border border-slate-200 p-6 rounded-xl shadow-lg"):
            with ui.row().classes("w-full justify-between items-center mb-6 pb-4 border-b border-slate-200"):
                with ui.row().classes("items-center gap-3"):
                    ui.icon("settings", size="28px").classes("text-indigo-700")
                    with ui.column().classes("gap-0"):
                        ui.label("⚙️ 환경 설정 (Configuration)").classes("text-xl font-bold text-slate-900")
                        ui.label("ComfyUI 연동 주소, 기본 체크포인트, 해상도 및 샘플링 파라미터를 수정합니다.").classes("text-xs text-slate-600")

                with ui.row().classes("items-center gap-2"):
                    ui.button("기본값 복원", icon="restart_alt", on_click=reset_to_defaults).props("outline color=grey-7 dense size=sm")
                    ui.button("설정 저장", icon="save", on_click=save_settings).props("unelevated color=indigo-6 text-color=white font-bold px-5")

            _render_runtime_section(form, available_rosters)
            _render_anima_section(form, anima_options)
            _render_upscaler_section(form, upscaler_options)
            _render_censor_section(form)
