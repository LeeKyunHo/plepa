"""
plepa_gui.pages.pose_pack_view
포즈 팩 작품의 포즈 관리 화면(읽기 전용).

팩 포즈는 발행 잠금으로 고정되므로 화면에서 고칠 수 없다. 그룹 칩으로 나눠 보여 주고,
명시 필드(의상 칸·장면·인원·배경·방향·검열·안정성)와 프롬프트를 읽기 전용으로 표시한다.
저장은 서비스(`PoseService.update_pose`)에서도 거부한다(이중 보호).
"""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from nicegui import ui
from plepa_engine.models import PoseEntry
from plepa_engine.pipeline.pack_rules import pack_background_text, pack_meta
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.pose_pack_selection import pack_groups
from plepa_engine.services.pose_service import default_pose_service
from plepa_gui.components.prompt_inspector import open_prompt_inspector_dialog

ALL_GROUPS = "__all__"
UNGROUPED = "__none__"

FIELD_ROWS = (
    ("group", "그룹"), ("outfit", "의상 칸"), ("scene", "장면"), ("people", "인원"),
    ("background", "배경 적용"), ("background_id", "배경 ID"), ("orientation", "방향"),
    ("censor", "검열"), ("stability", "안정성"),
)


def group_chip_options(db: Dict[str, PoseEntry]) -> List[tuple]:
    """(키, 표시 이름, 개수) 목록. 첫 칩은 전체, 그룹 없는 포즈가 있으면 마지막에 미분류."""
    out = [(ALL_GROUPS, "전체", len(db))]
    for name in pack_groups(db):
        out.append((name, name, sum(1 for e in db.values() if (pack_meta(e) or {}).get("group") == name)))
    ungrouped = sum(1 for e in db.values() if not (pack_meta(e) or {}).get("group"))
    if ungrouped:
        out.append((UNGROUPED, "미분류", ungrouped))
    return out


def codes_in_group(db: Dict[str, PoseEntry], group_key: str) -> List[str]:
    if group_key == ALL_GROUPS:
        return sorted(db)
    want = "" if group_key == UNGROUPED else group_key
    return sorted(c for c, e in db.items() if ((pack_meta(e) or {}).get("group") or "") == want)


def pack_title(db: Dict[str, PoseEntry]) -> str:
    meta = next((pack_meta(e) for e in db.values()), None) or {}
    return f"{meta.get('id', '?')} v{meta.get('version', '?')}"


def _render_detail(card: Any, entry: Optional[PoseEntry], roster: str) -> None:
    card.clear()
    if entry is None:
        return
    meta = pack_meta(entry) or {}
    with card:
        with ui.row().classes("w-full justify-between items-center mb-4 pb-3 border-b border-slate-200"):
            with ui.column().classes("gap-0"):
                ui.label(f"#{entry.code} {entry.label}").classes("text-xl font-bold text-slate-900")
                ui.label("포즈 팩 포즈 · 읽기 전용 (고치려면 팩 새 버전을 만드세요)").classes("text-xs text-amber-700")
            ui.button("프롬프트 검사기", icon="search", on_click=lambda: _inspect(entry, roster)).props("outline color=info dense size=sm")
        with ui.grid(columns=2).classes("w-full gap-x-6 gap-y-1 text-sm mb-4"):
            for key, label in FIELD_ROWS:
                ui.label(label).classes("text-slate-500")
                ui.label(str(meta.get(key) or "-")).classes("font-mono text-slate-900")
        for title, value in (("SDXL 프롬프트", entry.prompt), ("추가 네거티브", entry.negative_add), ("배경 문구", pack_background_text(entry) or "")):
            ui.label(title).classes("text-xs font-bold text-emerald-700 mt-2")
            ui.textarea(value=value or "").props("readonly outlined autogrow").classes("w-full font-mono text-xs")


def _inspect(entry: PoseEntry, roster: str) -> None:
    chars = default_character_service.list_characters(roster=roster)
    if not chars:
        ui.notify("이 작품에 캐릭터가 없어 검사할 수 없습니다.", type="warning")
        return
    from plepa_engine.models import CharacterConfig

    _, schema, path = chars[0]
    try:
        char = CharacterConfig.from_dict(schema.model_dump(), file_path=path)
        open_prompt_inspector_dialog(char, entry, bg_prompt=pack_background_text(entry) or "")
    except Exception as exc:  # noqa: BLE001 - 화면에 원인만 알린다
        ui.notify(f"프롬프트 조립 실패: {exc}", type="negative")


def render_pack_poses_page(roster: str) -> None:
    """팩 작품 포즈 화면 본문(헤더는 호출 측에서 그린다)."""
    db = default_pose_service.load_pose_db(engine="sdxl", roster=roster)
    state: Dict[str, Any] = {"group": ALL_GROUPS, "code": next(iter(sorted(db)), None)}
    with ui.row().classes("w-full max-w-7xl mx-auto p-6 gap-6 items-start"):
        with ui.card().classes("w-[420px] bg-white border border-slate-200 p-4 rounded-xl shadow-lg"):
            ui.label(f"📦 포즈 팩 {pack_title(db)}").classes("text-lg font-bold text-slate-900")
            ui.label(f"작품 '{roster}' · {len(db)}종 · 읽기 전용").classes("text-xs text-slate-600 mb-2")
            chips = ui.row().classes("w-full gap-1 flex-wrap")
            items = ui.column().classes("w-full gap-2 max-h-[620px] overflow-y-auto pr-1 mt-3")
        detail = ui.card().classes("flex-1 bg-white border border-slate-200 p-6 rounded-xl shadow-lg min-h-[600px]")

    def refresh() -> None:
        chips.clear()
        with chips:
            for key, label, count in group_chip_options(db):
                color = "indigo-6" if key == state["group"] else "grey-5"
                ui.button(f"{label} ({count})", on_click=lambda k=key: select_group(k)).props(f"unelevated dense size=sm color={color}")
        items.clear()
        with items:
            for code in codes_in_group(db, state["group"]):
                e = db[code]
                sel = "bg-indigo-50 border-indigo-300" if code == state["code"] else "bg-slate-50 border-transparent hover:bg-slate-100"
                with ui.row().classes(f"w-full p-2.5 rounded-lg cursor-pointer border {sel}").on("click", lambda c=code: select_code(c)):
                    ui.label(f"#{code} {e.label}").classes("text-sm font-bold flex-1")
                    if (pack_meta(e) or {}).get("stability") == "unstable":
                        ui.badge("불안정", color="warning").props("dense")
        _render_detail(detail, db.get(state["code"]) if state["code"] else None, roster)

    def select_group(key: str) -> None:
        state["group"] = key
        codes = codes_in_group(db, key)
        if state["code"] not in codes:
            state["code"] = codes[0] if codes else None
        refresh()

    def select_code(code: str) -> None:
        state["code"] = code
        refresh()

    refresh()
