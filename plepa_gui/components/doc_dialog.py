"""
plepa_gui.components.doc_dialog
제작법 문서를 화면 안에서 펼쳐 보는 창. 파일을 열 때마다 새로 읽으므로 문서만 고치면 화면에도 바로 반영됩니다.
"""

from __future__ import annotations

import re

from nicegui import ui

from plepa_engine.config import DATA_DIR

GUIDE_DIR = DATA_DIR.parent / "docs" / "애니마"
CHARACTER_GUIDE = "캐릭터_조립법.md"
POSE_GUIDE = "포즈_제작법.md"
_LINK_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")


def read_guide(name: str) -> str:
    """화면용 문서 본문. 다른 파일로 가는 링크는 화면에서 열리지 않으므로 글자만 남깁니다."""
    path = GUIDE_DIR / name
    if not path.is_file():
        return f"문서가 없습니다: {name}"
    return _LINK_RE.sub(r"\1", path.read_text(encoding="utf-8"))


def open_guide_dialog(name: str) -> None:
    with ui.dialog() as dialog, ui.card().classes("w-full p-6 bg-white text-slate-900").style("max-width: 56rem"):
        with ui.row().classes("w-full justify-between items-center"):
            ui.label(f"docs/애니마/{name}").classes("text-xs text-slate-500 font-mono")
            ui.button(icon="close", on_click=dialog.close).props("flat round dense color=grey-7")
        with ui.column().classes("w-full max-h-[75vh] overflow-y-auto"):
            ui.markdown(read_guide(name)).classes("w-full text-sm")
    dialog.on("hide", dialog.delete)
    dialog.open()


def guide_button(label: str, name: str) -> None:
    ui.button(label, icon="menu_book", on_click=lambda: open_guide_dialog(name)).props("flat dense size=sm color=indigo-6")
