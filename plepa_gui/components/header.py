"""
plepa_gui.components.header
상단 네비게이션 바, 전역 백그라운드 배치 상태 모니터 및 ComfyUI 연결 감시 컴포넌트.
"""

from __future__ import annotations

import os
import time
from typing import List, Optional
from nicegui import ui, run
from plepa_engine.comfy_client import ComfyClient
from plepa_engine.config import COMFY_HOST, DEFAULT_ROSTER, PROJECTS_DIR
from plepa_engine.folder_env import FOLDER_NAME
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.config_service import default_config_service
from plepa_engine.services.health_service import (
    DiagnosticResult,
    default_health_service,
)
from plepa_engine.services.asset_scope import is_archive_folder
from plepa_engine.services.job_manager import global_job_manager
from plepa_gui.components.job_controls import open_resume_dialog

_ACTIVE_ROSTER = {"value": "", "manual": False, "ts": 0.0, "remember": False}


def enable_roster_memory() -> None:
    """마지막으로 고른 작품을 설정 파일에서 불러오고, 이후 선택도 저장합니다 (서버 시작 시 1회 호출)."""
    _ACTIVE_ROSTER["remember"] = True
    last = str(default_config_service.get_config().get("last_roster") or "")
    if last and (PROJECTS_DIR / last / "characters").is_dir():
        _ACTIVE_ROSTER.update({"value": last, "manual": True, "ts": time.monotonic()})


def detect_latest_generated_roster(rosters: Optional[List[str]] = None) -> str:
    """가장 최근에 이미지가 생성된 활성 로스터를 반환합니다(생성 이미지 없을 시 DEFAULT_ROSTER 폴백)."""
    candidates = rosters if rosters is not None else get_available_rosters()
    best_roster = ""
    best_mtime = -1.0
    for r_name in candidates:
        assets_dir = PROJECTS_DIR / r_name / "assets"
        if not assets_dir.is_dir():
            continue
        for root, dirs, files in os.walk(assets_dir):
            dirs[:] = [d for d in dirs if not is_archive_folder(d) and not d.startswith(".")]
            for fname in files:
                if not fname.lower().endswith((".webp", ".png", ".jpg", ".jpeg")):
                    continue
                try:
                    mtime = os.stat(os.path.join(root, fname)).st_mtime
                except OSError:
                    continue
                if mtime > best_mtime:
                    best_mtime = mtime
                    best_roster = r_name
    if best_roster:
        return best_roster
    if DEFAULT_ROSTER in candidates:
        return DEFAULT_ROSTER
    return candidates[0] if candidates else DEFAULT_ROSTER


def get_available_rosters(
    include_legacy: bool = False,
    ensure_roster: Optional[str] = None,
) -> List[str]:
    """사용 가능한 로스터 폴더 목록을 반환합니다 (기본: status='legacy' 제외)."""
    rosters = default_character_service.list_rosters(include_legacy=include_legacy)
    if (
        ensure_roster
        and ensure_roster not in rosters
        and (PROJECTS_DIR / ensure_roster / "characters").is_dir()
    ):
        rosters = [*rosters, ensure_roster]
    return rosters or default_character_service.list_rosters(include_legacy=True) or [DEFAULT_ROSTER]


def get_active_roster() -> str:
    """현재 전역 활성 로스터를 반환합니다 (미선택 초기 접속 시 최근 이미지 생성 로스터 자동 선택)."""
    current = _ACTIVE_ROSTER["value"]
    available = get_available_rosters()
    is_valid = bool(current and (current in available or (PROJECTS_DIR / current / "characters").is_dir()))
    if is_valid and _ACTIVE_ROSTER.get("manual"):
        return current
    if is_valid and (time.monotonic() - float(_ACTIVE_ROSTER.get("ts") or 0.0)) < 30.0:
        return current
    picked = detect_latest_generated_roster(available)
    _ACTIVE_ROSTER.update({"value": picked, "manual": False, "ts": time.monotonic()})
    return picked


def _sync_header_select(roster: str) -> None:
    """페이지 안에서 작품을 바꿔도 상단 선택 상자가 같은 작품을 가리키게 합니다 (화면 밖 호출은 무시)."""
    try:
        select = getattr(ui.context.client, "_plepa_header_roster_select", None)
        if select is not None and select.value != roster and roster in select.options:
            select.set_value(roster)
    except Exception:  # noqa: BLE001 - 화면 없이 호출된 경우
        pass


def set_active_roster(roster: str, manual: bool = True) -> None:
    """전역 활성 로스터를 설정합니다."""
    _ACTIVE_ROSTER.update({"value": roster, "manual": bool(manual and roster), "ts": time.monotonic()})
    _sync_header_select(roster)
    if manual and roster and _ACTIVE_ROSTER["remember"]:
        if default_config_service.get_config().get("last_roster") != roster:
            default_config_service.save_config({"last_roster": roster})


def open_diagnostics_dialog() -> None:
    """통합 진단 창 열기."""
    with ui.dialog() as dialog, ui.card().classes("w-full max-w-4xl p-6 bg-white text-slate-900 border border-slate-200 rounded-xl shadow-xl"):
        with ui.row().classes("w-full justify-between items-center mb-4 pb-3 border-b border-slate-200"):
            with ui.row().classes("items-center gap-2"):
                ui.label("🩺 통합 진단").classes("text-lg font-bold text-indigo-700")
                ui.label("애니마 항목을 먼저, 공통 항목을 뒤에 봅니다").classes("text-xs text-slate-500")
            ui.button(icon="close", on_click=dialog.close).props("flat round dense color=grey-7")

        container = ui.column().classes("w-full gap-3")

        def run_test():
            container.clear()
            with container:
                with ui.row().classes("items-center gap-3 py-6 justify-center w-full"):
                    ui.spinner("dots", size="lg", color="primary")
                    ui.label("점검하는 중입니다... (약 5~8초)").classes("text-sm text-indigo-700 font-medium")

            def worker():
                return default_health_service.run_full_diagnostics(check_comfy=True)

            async def on_complete():
                results = await run.io_bound(worker)
                container.clear()
                with container:
                    pass_cnt = sum(1 for r in results if r.status == "PASS")
                    warn_cnt = sum(1 for r in results if r.status == "WARN")
                    fail_cnt = sum(1 for r in results if r.status == "FAIL")
                    total_ms = sum(r.duration_ms for r in results)

                    summary_bg = "bg-emerald-50 border-emerald-300" if fail_cnt == 0 else "bg-rose-50 border-rose-300"
                    with ui.card().classes(f"w-full p-4 border rounded-lg {summary_bg} text-slate-800 shadow-none"):
                        with ui.row().classes("w-full justify-between items-center"):
                            with ui.row().classes("items-center gap-4"):
                                if fail_cnt == 0:
                                    ui.label("✔ 멈추게 하는 문제 없음").classes("text-base font-bold text-emerald-700")
                                else:
                                    ui.label("🚨 고쳐야 할 문제 있음").classes("text-base font-bold text-rose-700")
                                ui.label(f"검사 항목: {len(results)}개 중 {pass_cnt} 통과 | {warn_cnt} 주의 | {fail_cnt} 결함").classes("text-xs text-slate-700")
                            ui.label(f"총 소요: {total_ms/1000.0:.2f}초").classes("text-xs font-mono text-slate-500")

                    with ui.column().classes("w-full gap-2 mt-2"):
                        for r in results:
                            badge_color = "positive" if r.status == "PASS" else ("warning" if r.status == "WARN" else "negative")
                            icon_name = "check_circle" if r.status == "PASS" else ("warning" if r.status == "WARN" else "error")

                            with ui.card().classes("w-full p-3 bg-slate-50 border border-slate-200 rounded-lg hover:border-slate-300 transition-all shadow-none"):
                                with ui.row().classes("w-full justify-between items-center"):
                                    with ui.row().classes("items-center gap-3"):
                                        ui.badge(f"{r.stage_index:02d}", color="grey-7").props("rounded")
                                        ui.icon(icon_name, color=badge_color).classes("text-lg")
                                        with ui.column().classes("gap-0"):
                                            ui.label(f"{r.category} · {r.name}").classes("text-sm font-bold text-slate-900")
                                            ui.label(r.message).classes("text-xs text-slate-600")
                                    with ui.row().classes("items-center gap-3"):
                                        ui.badge(r.status, color=badge_color).props("rounded font-bold")
                                        ui.label(f"{r.duration_ms:.1f}ms").classes("text-xs font-mono text-slate-500")

                                if r.details:
                                    with ui.expansion("상세 내역 보기", icon="info").classes("w-full text-xs text-slate-600 mt-1"):
                                        for d in r.details:
                                            ui.label(f"• {d}").classes("font-mono text-slate-700 text-xs py-0.5")

            ui.timer(0.1, on_complete, once=True)

        run_test()

        with ui.row().classes("w-full justify-between items-center mt-4 pt-3 border-t border-slate-200"):
            ui.button("재진단", icon="refresh", on_click=run_test).props("outline color=primary dense size=sm")
            ui.button("닫기", on_click=dialog.close).props("outline color=grey-7 dense size=sm")

    dialog.open()


def render_header(current_page: str = "") -> None:
    """공통 상단 네비게이션 헤더 렌더링 (화이트 스튜디오 & 명확한 버튼 구분)."""
    with ui.header().classes("plepa-header-bar px-3 py-1.5 items-center justify-between gap-2"):
        with ui.row().classes("items-center gap-2 shrink-0"):
            with ui.row().classes("items-center gap-1.5 cursor-pointer px-2 py-1 rounded-lg bg-indigo-50 border border-indigo-200").on(
                "click", lambda: ui.navigate.to("/")
            ):
                ui.label("⚡ PLEPA").classes("text-base font-extrabold tracking-wider text-indigo-700")
                ui.label(FOLDER_NAME.upper()).classes("text-[10px] font-bold px-1.5 py-0.5 rounded bg-indigo-600 text-white")

        with ui.row().classes("items-center gap-1 border-l border-r border-slate-200 px-2 flex-wrap"):
            nav_items = [
                ("캐릭터 관리", "/characters", "person"),
                ("포즈 DB", "/poses", "accessibility_new"),
                ("배경 프리셋", "/backgrounds", "wallpaper"),
                ("포즈 세트", "/pose-sets", "collections_bookmark"),
                ("배치 생성", "/generate", "auto_awesome"),
                ("갤러리", "/gallery", "photo_library"),
                ("모바일 뷰어", "/mobile", "smartphone"),
                ("환경 설정", "/settings", "settings"),
            ]
            for label, route, icon in nav_items:
                is_active = (current_page == route) or (route == "/gallery" and current_page in ("", "/"))
                cls_name = "plepa-nav-btn-active text-xs" if is_active else "plepa-nav-btn text-xs"
                ui.button(label, icon=icon, on_click=lambda r=route: ui.navigate.to(r)).props("flat no-caps dense").classes(cls_name)

        with ui.row().classes("items-center gap-1.5 shrink-0"):
            ui.button("🩺 진단", on_click=open_diagnostics_dialog).props("outline dense color=indigo-7 no-caps").classes(
                "plepa-action-btn text-xs bg-white"
            ).tooltip("포즈 자료, 모델 파일, 문구 변환 등 통합 진단")

            available_rosters = get_available_rosters()
            current_r = get_active_roster()

            def on_roster_changed(e):
                if not e.value or e.value == get_active_roster():
                    return
                set_active_roster(e.value)
                ui.notify(f"📁 활성 로스터가 '{e.value}'(으)로 변경되었습니다.", type="info")
                ui.navigate.reload()

            with ui.row().classes("items-center gap-1.5 pl-2 border-l border-slate-200"):
                ui.label("📁").classes("text-sm")
                header_roster_select = ui.select(
                    options=available_rosters,
                    value=current_r,
                    on_change=on_roster_changed
                ).props("dense outlined options-dense").classes("w-32 text-xs font-bold").tooltip("전역 활성 로스터 선택 (페이지 공통 적용)")
                try:
                    setattr(ui.context.client, "_plepa_header_roster_select", header_roster_select)
                except Exception:
                    pass

            def _on_header_queue_click():
                try:
                    cb = getattr(ui.context.client, "_plepa_toggle_queue_cb", None)
                except Exception:
                    cb = None
                if callable(cb):
                    cb()
                else:
                    ui.navigate.to("/gallery?open_queue=1")

            header_queue_btn = ui.button(
                "리롤·대기열 (0)", icon="history", on_click=_on_header_queue_click
            ).props("outline no-caps color=blue-7 dense size=sm").classes("plepa-action-btn bg-white text-xs").tooltip("어디서든 리롤·대기열 열기/닫기")

            job_badge = ui.badge("", color="amber-6").props("rounded").classes("px-3 py-1 text-xs cursor-pointer font-bold").on(
                "click", lambda: ui.navigate.to("/generate")
            )
            job_badge.set_visibility(False)
            resume_badge = ui.badge("", color="deep-orange-7").props("rounded").classes("px-3 py-1 text-xs cursor-pointer font-bold").on(
                "click", open_resume_dialog
            )
            resume_badge.set_visibility(False)

            def update_job_status():
                status = global_job_manager.get_status()
                left = len(status["resumable_jobs"])
                q_len = status.get("queue_length", 0)
                done_len = len(status.get("completed_items") or [])
                resume_badge.set_text(f"⏸ 남은 작업 {left}건 · 눌러서 이어 하기")
                resume_badge.set_visibility(left > 0)
                if status["is_running"]:
                    pct = int(status["percentage"] * 100)
                    q_txt = f" · 대기 {q_len}" if q_len > 0 else ""
                    job_badge.set_text(f"⚡ 생성 진행 중: {status['current']}/{status['total']} ({pct}%){q_txt}")
                    job_badge.props("color=primary text-color=white font-bold")
                    job_badge.set_visibility(True)
                    header_queue_btn.set_text(f"진행 1 · 대기 {q_len} · 완료 {done_len}" if q_len > 0 else f"진행 1 · 완료 {done_len}")
                    header_queue_btn.props(remove="outline", add="unelevated color=blue-7 text-color=white dense size=sm")
                else:
                    job_badge.set_visibility(False)
                    if done_len > 0:
                        header_queue_btn.set_text(f"새 완성 {done_len}건")
                        header_queue_btn.props(remove="outline", add="unelevated color=teal-7 text-color=white dense size=sm")
                    else:
                        header_queue_btn.set_text("리롤·대기열 (0)")
                        header_queue_btn.props(remove="unelevated text-color", add="outline color=blue-7 dense size=sm")

            ui.timer(1.0, update_job_status)

            client = ComfyClient(host=COMFY_HOST)
            is_connected = client.check_connection()
            status_color = "positive" if is_connected else "negative"
            status_text = "ComfyUI 연결됨" if is_connected else "ComfyUI 오프라인"
            comfy_badge = ui.badge(status_text, color=status_color).props("rounded").classes("px-2.5 py-1 text-xs font-semibold")

            def refresh_status():
                connected = client.check_connection()
                comfy_badge.set_text("ComfyUI 연결됨" if connected else "ComfyUI 오프라인")
                comfy_badge.props(f"color={'positive' if connected else 'negative'}")
                if connected:
                    ui.notify("ComfyUI 서버와 정상 연결되었습니다.", type="positive")
                else:
                    ui.notify("ComfyUI 서버에 연결할 수 없습니다. (127.0.0.1:8188)", type="warning")

            ui.button(icon="refresh", on_click=refresh_status).props("outline round dense size=sm color=grey-7").classes("bg-white").tooltip("ComfyUI 연결 새로고침")

