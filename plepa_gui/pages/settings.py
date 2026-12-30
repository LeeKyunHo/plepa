"""
plepa_gui.pages.settings
플에파 전역 환경 설정(ComfyUI, SDXL, 해상도, 스텝, 업스케일러 등) 편집 및 저장 페이지.
"""

from __future__ import annotations

from typing import Any, Dict, List

from nicegui import ui
from plepa_engine.anima import is_anima_checkpoint
from plepa_engine.anima_profiles import DEFAULT, profile_for
from plepa_engine.comfy_client import ComfyClient
from plepa_engine.config import (
    COMFY_HOST,
    DEFAULT_ENGINE,
    DEFAULT_ROSTER,
    DEFAULT_SDXL_CFG,
    DEFAULT_SDXL_CKPT,
    DEFAULT_SDXL_HEIGHT,
    DEFAULT_SDXL_SAMPLER,
    DEFAULT_SDXL_SCHEDULER,
    DEFAULT_SDXL_STEPS,
    DEFAULT_SDXL_WIDTH,
)
from plepa_engine.services.config_service import DEFAULT_CONFIG, default_config_service
from plepa_gui.components.header import get_available_rosters, render_header


def apply_settings_preset(
    preset_key: str,
    form: Dict[str, Any],
    config_svc: Any = default_config_service,
) -> Dict[str, Any]:
    """원클릭 체크포인트 프리셋을 폼에 반영하고 즉시 설정 파일(.plepa_state/config.json)에 영구 저장합니다."""
    if preset_key == "unholy":
        updates: Dict[str, Any] = {
            "sdxl_ckpt": DEFAULT_SDXL_CKPT,
            "sdxl_width": DEFAULT_SDXL_WIDTH,
            "sdxl_height": DEFAULT_SDXL_HEIGHT,
            "sdxl_steps": DEFAULT_SDXL_STEPS,
            "sdxl_cfg": DEFAULT_SDXL_CFG,
            "sdxl_sampler": DEFAULT_SDXL_SAMPLER,
            "sdxl_scheduler": DEFAULT_SDXL_SCHEDULER,
        }
    elif preset_key == "wai":
        updates = {
            "sdxl_ckpt": "waiIllustriousSDXL_v160.safetensors",
            "sdxl_width": 896,
            "sdxl_height": 1152,
            "sdxl_steps": 28,
            "sdxl_cfg": 6.0,
            "sdxl_sampler": "euler_ancestral",
            "sdxl_scheduler": "normal",
        }
    else:
        raise ValueError(f"알 수 없는 프리셋 키입니다: {preset_key}")

    form.update(updates)
    return config_svc.save_config(form)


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
            options={"anima": "애니마", "sdxl": "SDXL"},
            value=form["default_engine"] if form.get("default_engine") in ("anima", "sdxl") else DEFAULT_ENGINE,
            label="기본 생성 엔진",
            on_change=lambda e: form.update({"default_engine": e.value}),
        ).props("outlined dense options-dense").classes("w-48")

        ui.select(
            options=available_rosters,
            value=form["default_roster"],
            label="기본 로스터",
            on_change=lambda e: form.update({"default_roster": e.value}),
        ).props("outlined dense options-dense").classes("w-40")


def _render_anima_section(form: Dict[str, Any], ckpt_options: List[str]) -> None:
    """2. 애니마 엔진 파라미터 섹션을 렌더링합니다."""
    ui.label("🌸 애니마 엔진 파라미터").classes("text-sm font-bold text-pink-700 mt-4 mb-2")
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


def _render_sdxl_section(
    form: Dict[str, Any],
    ckpt_options: List[str],
    discovered_models: Dict[str, Any],
) -> None:
    """2. SDXL 엔진 파라미터 및 원클릭 프로필 프리셋 바를 렌더링합니다."""
    with ui.row().classes("w-full items-center justify-between mt-4 mb-2"):
        with ui.row().classes("items-center gap-2"):
            ui.label("🏷️ SDXL 엔진 파라미터").classes("text-sm font-bold text-emerald-700")
        if discovered_models.get("checkpoints"):
            ui.label(f"✓ ComfyUI 체크포인트 {len(discovered_models['checkpoints'])}종 감지됨").classes("text-xs text-emerald-700/80")
        else:
            ui.label("⚠️ ComfyUI 미가동 (직접 입력 가능)").classes("text-xs text-indigo-700/80")

    with ui.row().classes("w-full items-center gap-2 p-2 bg-emerald-50 border border-emerald-700/40 rounded-lg mb-3"):
        ui.label("⚡ 원클릭 프로필 프리셋:").classes("text-xs font-bold text-emerald-700 mr-1")

        def apply_unholy():
            apply_settings_preset("unholy", form)
            ui.notify(f"🔥 Unholy Desire v9.0 프로필 저장 완료 ({DEFAULT_SDXL_WIDTH}x{DEFAULT_SDXL_HEIGHT}, CFG {DEFAULT_SDXL_CFG}, {DEFAULT_SDXL_STEPS}스텝)", type="positive")
            ui.navigate.reload()

        def apply_wai():
            apply_settings_preset("wai", form)
            ui.notify("✨ WAI-Illustrious v16 프로필 저장 완료 (896x1152, CFG 6.0, 28스텝)", type="positive")
            ui.navigate.reload()

        ui.button("🔥 Unholy Desire v9.0 (기본)", icon="bolt", on_click=apply_unholy).props(
            "unelevated dense size=xs color=emerald-600 text-white font-bold"
        ).tooltip(f"{DEFAULT_SDXL_WIDTH}x{DEFAULT_SDXL_HEIGHT} | {DEFAULT_SDXL_STEPS}스텝 | CFG {DEFAULT_SDXL_CFG} | {DEFAULT_SDXL_SAMPLER} {DEFAULT_SDXL_SCHEDULER}")
        ui.button("✨ WAI-Illustrious v16", icon="auto_awesome", on_click=apply_wai).props(
            "unelevated dense size=xs color=indigo-600 text-white font-bold"
        ).tooltip("896x1152 | 28스텝 | CFG 6.0 | euler_ancestral normal")

    with ui.column().classes("w-full gap-3 p-4 bg-slate-50 rounded-xl border border-slate-200 mb-4"):
        if ckpt_options:
            ui.select(
                options=ckpt_options,
                value=form.get("sdxl_ckpt", DEFAULT_SDXL_CKPT),
                label="SDXL 체크포인트 모델 선택 (models/checkpoints)",
                on_change=lambda e: form.update({"sdxl_ckpt": e.value}),
            ).props("outlined dense options-dense use-input new-value-mode=add-unique").classes("w-full").tooltip("드롭다운에서 선택하거나 직접 입력할 수 있습니다.")
        else:
            ui.input(
                "SDXL 체크포인트 모델명 (확장자 포함)",
                value=form.get("sdxl_ckpt", DEFAULT_SDXL_CKPT),
                on_change=lambda e: form.update({"sdxl_ckpt": e.value}),
            ).props("outlined dense").classes("w-full")

        with ui.row().classes("w-full gap-4"):
            ui.number("기본 가로 해상도 (width)", value=form.get("sdxl_width", DEFAULT_SDXL_WIDTH), on_change=lambda e: form.update({"sdxl_width": int(e.value) if e.value is not None else DEFAULT_SDXL_WIDTH})).props("outlined dense").classes("w-1/4")
            ui.number("기본 세로 해상도 (height)", value=form.get("sdxl_height", DEFAULT_SDXL_HEIGHT), on_change=lambda e: form.update({"sdxl_height": int(e.value) if e.value is not None else DEFAULT_SDXL_HEIGHT})).props("outlined dense").classes("w-1/4")
            ui.number("샘플링 스텝 수 (steps)", value=form.get("sdxl_steps", DEFAULT_SDXL_STEPS), on_change=lambda e: form.update({"sdxl_steps": int(e.value) if e.value is not None else DEFAULT_SDXL_STEPS})).props("outlined dense").classes("w-1/4")
            ui.number("CFG 스케일 (cfg)", value=form.get("sdxl_cfg", DEFAULT_SDXL_CFG), step=0.1, on_change=lambda e: form.update({"sdxl_cfg": float(e.value) if e.value is not None else DEFAULT_SDXL_CFG})).props("outlined dense").classes("w-1/4")

        with ui.row().classes("w-full gap-4"):
            ui.input("샘플러 (sampler)", value=form.get("sdxl_sampler", DEFAULT_SDXL_SAMPLER), on_change=lambda e: form.update({"sdxl_sampler": e.value})).props("outlined dense").classes("w-1/2")
            ui.input("스케줄러 (scheduler)", value=form.get("sdxl_scheduler", DEFAULT_SDXL_SCHEDULER), on_change=lambda e: form.update({"sdxl_scheduler": e.value})).props("outlined dense").classes("w-1/2")


def _render_upscaler_section(form: Dict[str, Any], upscaler_options: List[str]) -> None:
    """4. AI 보정 및 업스케일러 섹션을 렌더링합니다."""
    ui.label("✨ AI 보정 및 업스케일러").classes("text-sm font-bold text-indigo-700 mt-4 mb-2")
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

    ckpt_options = _get_select_options(discovered_models.get("checkpoints", []), form.get("sdxl_ckpt", DEFAULT_SDXL_CKPT))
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
            opened = form.get("default_engine", DEFAULT_ENGINE) == "sdxl"
            with ui.expansion("SDXL 설정 (엔진을 SDXL로 바꿨을 때만 사용)", icon="inventory_2", value=opened).classes("w-full"):
                _render_sdxl_section(form, ckpt_options, discovered_models)
            _render_upscaler_section(form, upscaler_options)
