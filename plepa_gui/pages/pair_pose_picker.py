"""
plepa_gui.pages.pair_pose_picker
배치 생성 화면의 애니마 전용 포즈(1인 범용, 2~3인) 선택 상자. 고른 포즈를 "코드 직접 입력" 표현식으로 넘긴다.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List

from nicegui import ui

from plepa_engine.anima_pairs import load_pair_entries, pair_meta
from plepa_engine.anima_solo import load_general_entries
from plepa_gui.pages.pack_pose_choices import block_core_set_on_pack

_STATUS_MARK = {"check": " ⚠️", "untested": " ❔"}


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


def render_anima_pose_pickers(state: Dict[str, Any], widgets: Dict[str, Any], on_mode_changed: Callable[[str], None]) -> None:
    """범용 포즈와 2~3인 포즈를 고르는 상자를 그린다. 두 상자에서 고른 코드를 합쳐 직접 입력 칸에 넣는다."""
    chosen: Dict[str, List[str]] = {"general": [], "pair": []}

    def _changed(kind: str, codes: List[str]) -> None:
        chosen[kind] = sorted(codes)
        merged = chosen["general"] + chosen["pair"]
        if not merged or block_core_set_on_pack(state["roster"]):
            return
        state["custom_pose_expr"] = ",".join(merged)
        widgets["mode_set_btn"].value = "코드 직접 입력"
        on_mode_changed("코드 직접 입력")

    def _picker(kind: str, label: str, options: Dict[str, str], tip: str) -> Any:
        box = ui.select(
            options=options, multiple=True, label=label, on_change=lambda e: _changed(kind, list(e.value or [])),
        ).props("dense outlined options-dense use-chips clearable").classes("w-full text-xs mb-2 max-h-40 overflow-y-auto")
        box.tooltip(tip)
        return box

    general = general_pose_options()
    with ui.row().classes("w-full items-center gap-2 no-wrap"):
        box = _picker("general", "🎭 범용 포즈 고르기 (1인)", general, "여러 채팅 장면에 돌려 쓰는 1인 표정과 동작입니다.")
        ui.button("전체", on_click=lambda: box.set_value(list(general))).props("flat dense size=sm").tooltip("범용 포즈 전체 선택")
    _picker("pair", "👥 2~3인 포즈 고르기", pair_pose_options(),
            "함께 나올 캐릭터는 아래 '다인 포즈 페어 캐릭터'에 적습니다. 비우면 남자 자리에 기본 상대역이 들어갑니다.")
