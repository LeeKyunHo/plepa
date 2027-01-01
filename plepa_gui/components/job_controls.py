"""
plepa_gui.components.job_controls
배치 작업 공용 대화상자: 시작 확인(장수·예상 시간), 중단 범위 선택, 남은 작업 이어 하기.
"""

from __future__ import annotations

from typing import Callable, List, Optional

from nicegui import ui
from plepa_engine.services.batch_estimate import average_seconds, estimate_batch, estimate_lines, format_duration, partner_notice
from plepa_engine.services.generation_service import GenerationParams
from plepa_engine.services.job_manager import global_job_manager

_CARD = "w-[460px] max-w-[95vw] p-5 bg-white text-slate-900 rounded-xl gap-2"


def _confirm(title: str, lines: List[str], ok_label: str, on_ok: Callable[[], None]) -> None:
    with ui.dialog() as dlg, ui.card().classes(_CARD):
        ui.label(title).classes("text-lg font-bold")
        for line in lines:
            ui.label(line).classes("text-sm text-slate-700")
        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("취소", on_click=dlg.close).props("flat color=grey-7")
            ui.button(ok_label, on_click=lambda: (dlg.close(), on_ok())).props("unelevated color=indigo-6 text-color=white")
    dlg.open()


def confirm_batch_start(params: GenerationParams, on_ok: Callable[[], None]) -> None:
    """배치 규모를 보여 주고 확인을 받은 뒤 on_ok를 실행한다. 만들 것이 없으면 알리고 끝낸다."""
    try:
        est = estimate_batch(params, global_job_manager.get_status()["completed_items"])
    except Exception as exc:  # noqa: BLE001 - 잘못된 포즈 표현식 등은 시작 전에 화면에 알린다
        ui.notify(f"시작할 수 없습니다: {exc}", type="negative", multi_line=True)
        return
    if est.total == 0 and est.needs_partner:
        ui.notify(partner_notice(est.needs_partner), type="warning", multi_line=True)
        return
    if est.total == 0:
        ui.notify("선택한 캐릭터에게 쓸 수 있는 포즈가 없습니다.", type="warning")
        return
    if est.to_make == 0 and not est.free and not params.retry_qc_failed:
        ui.notify(f"대상 {est.total}장이 이미 모두 있습니다. 새로 만들 이미지가 없습니다.", type="positive")
        return
    _confirm("이대로 시작할까요?", estimate_lines(est), "시작", on_ok)


def confirm_missing_fill(char_count: int, image_count: int, on_ok: Callable[[], None]) -> None:
    """누락 채우기 전에 장수와 예상 시간을 보여 주고 확인을 받는다."""
    sec = average_seconds(global_job_manager.get_status()["completed_items"])
    _confirm(
        "누락된 이미지를 만들까요?",
        [f"캐릭터 {char_count}명 · 새로 만들 이미지 {image_count}장", f"{format_duration(image_count * sec)} (불량 재시도가 있으면 더 걸립니다)"],
        "시작", on_ok,
    )


def open_stop_dialog(on_done: Optional[Callable[[], None]] = None) -> None:
    """중단 범위를 고른다. 대기 중인 작업이 없으면 묻지 않고 바로 중단한다."""

    def stop(include_queue: bool) -> None:
        global_job_manager.cancel_job(include_queue=include_queue)
        ui.notify("지금 만드는 이미지까지 끝내고 멈춥니다." if include_queue else "이 작업만 멈추고 다음 작업으로 넘어갑니다.", type="warning")
        if on_done is not None:
            on_done()

    status = global_job_manager.get_status()
    waiting = status["queue_length"]
    if not status["is_running"]:
        return
    if not waiting:
        stop(True)
        return
    with ui.dialog() as dlg, ui.card().classes(_CARD):
        ui.label("어디까지 중단할까요?").classes("text-lg font-bold")
        ui.label(f"진행 중: {(status['active_job'] or {}).get('label', '')}").classes("text-sm text-slate-700 break-all")
        ui.label(f"대기 중인 작업이 {waiting}건 더 있습니다. 이미 만든 이미지는 그대로 남습니다.").classes("text-sm text-slate-700")
        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("계속 생성", on_click=dlg.close).props("flat color=grey-7")
            ui.button("이 작업만", on_click=lambda: (dlg.close(), stop(False))).props("outline color=negative")
            ui.button("전부 중단", on_click=lambda: (dlg.close(), stop(True))).props("unelevated color=negative text-color=white")
    dlg.open()


def open_resume_dialog() -> None:
    """남은 작업 목록을 보여 주고 이어 하거나 버린다."""
    status = global_job_manager.get_status()
    jobs = status["resumable_jobs"]
    if not jobs:
        ui.notify("이어 할 작업이 없습니다.", type="info")
        return

    def resume() -> None:
        dlg.close()
        ui.notify(f"남은 작업 {global_job_manager.resume_jobs()}건을 이어서 합니다. 이미 만든 이미지는 건너뜁니다.", type="positive")

    def discard() -> None:
        dlg.close()
        ui.notify(f"남은 작업 {global_job_manager.discard_resumable()}건을 목록에서 지웠습니다. 만든 이미지는 그대로입니다.", type="info")

    with ui.dialog() as dlg, ui.card().classes(_CARD):
        ui.label(f"남은 작업 {len(jobs)}건").classes("text-lg font-bold")
        if status["pause_reason"]:
            ui.label(status["pause_reason"]).classes("text-sm text-rose-700 break-all")
        for job in jobs[:8]:
            ui.label(f"· [{job['roster']}] {job['label']}").classes("text-xs text-slate-700 break-all")
        if len(jobs) > 8:
            ui.label(f"… 외 {len(jobs) - 8}건").classes("text-xs text-slate-500")
        with ui.row().classes("w-full justify-end gap-2 mt-2"):
            ui.button("나중에", on_click=dlg.close).props("flat color=grey-7")
            ui.button("목록에서 지우기", on_click=discard).props("outline color=grey-8")
            ui.button("이어 하기", icon="play_arrow", on_click=resume).props("unelevated color=indigo-6 text-color=white")
    dlg.open()
