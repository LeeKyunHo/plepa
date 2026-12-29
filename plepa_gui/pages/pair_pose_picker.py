"""
plepa_gui.pages.pair_pose_picker
배치 생성 화면의 애니마 2~3인 포즈 선택 상자. 고른 포즈를 "코드 직접 입력" 표현식으로 넘긴다.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, List

from nicegui import ui

from plepa_engine.anima_pairs import load_pair_entries, pair_meta
from plepa_gui.pages.pack_pose_choices import block_core_set_on_pack

_STATUS_MARK = {"check": " ⚠️", "untested": " ❔"}


def pair_pose_options() -> Dict[str, str]:
    """{코드: 표시 이름}. ⚠️는 결과 확인이 필요한 포즈, ❔는 아직 확인하지 않은 포즈."""
    options: Dict[str, str] = {}
    for code, pose in load_pair_entries().items():
        meta = pair_meta(pose)
        options[code] = f"{code} {pose.label} ({len(meta['slots'])}인){_STATUS_MARK.get(meta['status'], '')}"
    return options


def render_pair_pose_picker(state: Dict[str, Any], widgets: Dict[str, Any], on_mode_changed: Callable[[str], None]) -> Any:
    """2~3인 포즈를 여러 개 고르는 상자를 그린다. 고르면 쉼표로 이은 코드를 직접 입력 칸에 넣는다."""

    def _changed(codes: List[str]) -> None:
        if not codes or block_core_set_on_pack(state["roster"]):
            return
        state["custom_pose_expr"] = ",".join(sorted(codes))
        widgets["mode_set_btn"].value = "코드 직접 입력"
        on_mode_changed("코드 직접 입력")

    picker = ui.select(
        options=pair_pose_options(), multiple=True, label="👥 2~3인 포즈 고르기",
        on_change=lambda e: _changed(list(e.value or [])),
    ).props("dense outlined options-dense use-chips clearable").classes("w-full text-xs mb-2")
    return picker.tooltip("함께 나올 캐릭터는 아래 '다인 포즈 페어 캐릭터'에 적습니다. 비우면 남자 자리에 기본 상대역이 들어갑니다.")
