"""
plepa_gui.pages.censor_ledger
탐지기 A+B 후보 장부(candidates.jsonl) 검수·라벨링 웹 화면 (/censor-ledger).
후보마다 1.3배 밀착 크롭과 3.0배 주변 컨텍스트 크롭을 나란히 보여 주고 맞음/틀림/애매와 유형을 저장합니다.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote

from fastapi import HTTPException
from fastapi.responses import FileResponse
from nicegui import ui

from plepa_engine.censor.candidate_ledger import load_ledger, update_candidate_label
from plepa_engine.config import ROOT_DIR
from plepa_gui.components.header import render_header

DEFAULT_LEDGER_PATH = ROOT_DIR / "agent_runs" / "20270102_censor_ledger" / "candidates.jsonl"
FP_TYPES = (
    ("clothes_shadow_fx", "옷·그림자·이펙트"),
    ("side", "옆구리"),
    ("lower_abdomen", "아랫배"),
    ("other_round", "다른 둥근 부위"),
    ("hand", "손"),
    ("fragment", "조각"),
)
_ALLOWED_SUBDIRS = frozenset({"crops", "masks"})
_ALLOWED_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp"})
_STATUS_OPTIONS = {
    "unlabeled": "미라벨만",
    "all": "전체",
    "labeled": "라벨 완료",
    "pos": "맞음 (1)",
    "neg": "틀림 (0)",
    "ambiguous": "애매 (-1)",
}
_ROUTE_OPTIONS = {
    "all": "전체 경로",
    "caseA": "Case A만",
    "below_caseA": "below_caseA만",
    "mid_conf": "0.05~0.92",
    "ab_consensus": "A+B 합의",
    "fastpath": "Fast Path",
}


def filter_ledger_rows(
    rows: List[Dict[str, Any]],
    *,
    status_filter: str = "unlabeled",
    route_filter: str = "all",
    char_filter: str = "all",
) -> List[Dict[str, Any]]:
    """필터 조건(라벨 상태, 경로, 캐릭터)에 맞는 장부 행만 돌려줍니다."""
    out: List[Dict[str, Any]] = []
    for row in rows:
        lbl = row.get("label")
        if status_filter == "unlabeled" and lbl is not None:
            continue
        elif status_filter == "labeled" and lbl is None:
            continue
        elif status_filter == "pos" and lbl != 1:
            continue
        elif status_filter == "neg" and lbl != 0:
            continue
        elif status_filter == "ambiguous" and lbl != -1:
            continue

        route = str(row.get("route") or "")
        conf_b = float(row.get("conf_b") or 0.0)
        if route_filter == "caseA" and not (row.get("would_pass_case_a") or route.startswith("caseA")):
            continue
        elif route_filter == "below_caseA" and route != "below_caseA":
            continue
        elif route_filter == "mid_conf" and not (0.05 <= conf_b < 0.92):
            continue
        elif route_filter == "ab_consensus" and route != "ab_consensus":
            continue
        elif route_filter == "fastpath" and route != "fastpath":
            continue

        if char_filter not in ("all", "") and str(row.get("character") or "") != char_filter:
            continue
        out.append(row)
    return out


def compute_ledger_stats(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """장부 전체 진행률·라벨·Case A·오탐 유형별 통계를 계산합니다."""
    fp_counts: Counter[str] = Counter()
    pos = neg = amb = unlabeled = case_a = 0
    for row in rows:
        lbl = row.get("label")
        if lbl is None:
            unlabeled += 1
        elif lbl == 1:
            pos += 1
        elif lbl == 0:
            neg += 1
            fp_counts[str(row.get("fp_type") or "unspecified")] += 1
        elif lbl == -1:
            amb += 1
        if row.get("would_pass_case_a") or str(row.get("route") or "").startswith("caseA"):
            case_a += 1
    return {
        "total": len(rows),
        "labeled": pos + neg + amb,
        "unlabeled": unlabeled,
        "pos": pos,
        "neg": neg,
        "ambiguous": amb,
        "case_a": case_a,
        "fp_types": dict(sorted(fp_counts.items())),
    }


def resolve_safe_ledger_asset(ledger_dir: Path, rel_path: str) -> Optional[Path]:
    """`ledger_dir/{crops|masks}/...` 내부 파일만 허용하고 상위 경로 이탈(`..`)을 차단합니다."""
    raw = (rel_path or "").strip().replace("\\", "/")
    if not raw or ".." in raw.split("/") or raw.startswith("/"):
        return None
    parts = Path(raw).parts
    if len(parts) < 2 or parts[0] not in _ALLOWED_SUBDIRS:
        return None
    base = ledger_dir.resolve()
    cand = (base / raw).resolve()
    try:
        cand.relative_to(base)
    except ValueError:
        return None
    if cand.suffix.lower() not in _ALLOWED_EXTS or not cand.is_file():
        return None
    return cand


def register_censor_ledger_routes(app: Any) -> None:
    """검수 화면용 크롭·마스크 안전 서빙 API(`/api/censor-ledger/asset`)를 등록합니다."""
    if getattr(app.state, "_censor_ledger_routes_registered", False):
        return
    app.state._censor_ledger_routes_registered = True

    @app.get("/api/censor-ledger/asset")
    def api_censor_ledger_asset(ledger: str = "", rel: str = ""):
        ledger_path = Path(ledger) if ledger.strip() else DEFAULT_LEDGER_PATH
        allowed_root = (ROOT_DIR / "agent_runs").resolve()
        try:
            ledger_dir = ledger_path.resolve().parent
            ledger_dir.relative_to(allowed_root)
        except Exception:
            raise HTTPException(status_code=403, detail="허용되지 않은 장부 경로입니다.")
        target = resolve_safe_ledger_asset(ledger_dir, rel)
        if target is None:
            raise HTTPException(status_code=404, detail="크롭/마스크 파일을 찾을 수 없습니다.")
        return FileResponse(path=str(target))


def _asset_url(ledger_path: Path, rel_path: str) -> str:
    return f"/api/censor-ledger/asset?ledger={quote(str(ledger_path), safe='')}&rel={quote(rel_path, safe='')}"


def _build_meta_text(row: Dict[str, Any]) -> str:
    conf_a = row.get("conf_a")
    ca_txt = "-" if conf_a is None else f"{float(conf_a):.3f}"
    lbl_map = {None: "미라벨", 1: "맞음(1)", 0: "틀림(0)", -1: "애매(-1)"}
    return (
        f"ID: {row.get('candidate_id')}  |  캐릭터: {row.get('character')}  |  "
        f"포즈: {row.get('pose_code') or '-'} ({row.get('pose_cat') or '-'})  |  경로: {row.get('route')}\n"
        f"B={float(row.get('conf_b') or 0.0):.4f}  |  A={ca_txt}  |  "
        f"IoU={float(row.get('iou_ab') or 0.0):.3f}  |  IoMin={float(row.get('iomin_ab') or 0.0):.3f}  |  "
        f"면적비={float(row.get('area_ratio') or 0.0):.5f}  |  피부비={float(row.get('skin_ratio') or 0.0):.3f}\n"
        f"라벨: {lbl_map.get(row.get('label'), str(row.get('label')))}  |  오탐유형: {row.get('fp_type') or '-'}"
    )


def _render_ledger_stage(stage: Any, state: Dict[str, Any]) -> None:
    stage.clear()
    items = state["filtered"]
    with stage:
        if not items:
            ui.label("표시할 후보가 없습니다. 장부 파일이나 필터 조건을 확인하세요.").classes("text-sm text-slate-500 p-6")
            return
        row = items[state["idx"]]
        lp = Path(state["ledger_path"])
        ui.label(f"[{state['idx'] + 1} / {len(items)}]  {row.get('image_id')}").classes("text-sm font-semibold text-slate-700")
        with ui.row().classes("w-full gap-4 items-start flex-wrap md:flex-nowrap"):
            for title, rel in (("1.3배 밀착 크롭", row.get("crop_tight_path") or ""), ("3.0배 주변 크롭", row.get("crop_ctx_path") or "")):
                with ui.card().classes("flex-1 min-w-[280px] p-2 gap-1"):
                    ui.label(title).classes("text-xs font-semibold text-slate-600")
                    ui.image(_asset_url(lp, rel)).classes("w-full max-h-[420px] object-contain bg-slate-50 rounded")
        with ui.card().classes("w-full p-3 bg-slate-50"):
            ui.label(_build_meta_text(row)).classes("text-xs font-mono whitespace-pre-wrap text-slate-700")


def _build_ledger_controls(state: Dict[str, Any]) -> Dict[str, Any]:
    with ui.row().classes("w-full items-center justify-between flex-wrap gap-2"):
        ui.label("마스크 후보 장부 검수").classes("text-lg font-bold text-slate-800")
        stats_label = ui.label("").classes("text-xs font-mono text-slate-600")
    with ui.row().classes("w-full items-center gap-2 flex-wrap"):
        path_input = ui.input("장부 JSONL 경로", value=state["ledger_path"]).classes("flex-1 min-w-[280px]")
        status_sel = ui.select(_STATUS_OPTIONS, value="unlabeled", label="상태").classes("w-32")
        route_sel = ui.select(_ROUTE_OPTIONS, value="all", label="경로").classes("w-36")
        char_sel = ui.select({"all": "전체"}, value="all", label="캐릭터").classes("w-28")
        reload_btn = ui.button("불러오기").props("outline dense")
    stage = ui.column().classes("w-full gap-2")
    with ui.row().classes("w-full items-center gap-2 flex-wrap"):
        ui.label("오탐 유형:").classes("text-xs text-slate-600 font-semibold")
        fp_select = ui.select(dict(FP_TYPES), value="side").classes("w-44")
    with ui.row().classes("w-full items-center justify-between gap-2 flex-wrap"):
        with ui.row().classes("gap-2"):
            prev_btn = ui.button("← 이전").props("outline dense")
            next_btn = ui.button("다음 →").props("outline dense")
        with ui.row().classes("gap-2"):
            btn_pos = ui.button("맞음 (1)").props("color=positive")
            btn_neg = ui.button("틀림 (0)").props("color=negative")
            btn_amb = ui.button("애매 (-1)").props("color=warning")
    return {
        "stats_label": stats_label, "path_input": path_input, "status_sel": status_sel,
        "route_sel": route_sel, "char_sel": char_sel, "reload_btn": reload_btn, "stage": stage,
        "fp_select": fp_select, "prev_btn": prev_btn, "next_btn": next_btn,
        "btn_pos": btn_pos, "btn_neg": btn_neg, "btn_amb": btn_amb,
    }


def render_censor_ledger_page(default_ledger: Optional[Path] = None) -> None:
    """`/censor-ledger` 후보 장부 라벨링 화면을 렌더링합니다."""
    render_header(current_page="/censor-ledger")
    start_path = Path(default_ledger) if default_ledger else DEFAULT_LEDGER_PATH
    state: Dict[str, Any] = {
        "ledger_path": str(start_path), "rows": load_ledger(start_path), "filtered": [],
        "idx": 0, "status_filter": "unlabeled", "route_filter": "all", "char_filter": "all",
    }
    with ui.column().classes("w-full max-w-6xl mx-auto p-4 gap-3"):
        c = _build_ledger_controls(state)

    def _refresh_chars() -> None:
        opts = {"all": "전체", **{ch: ch for ch in sorted({str(r.get("character") or "") for r in state["rows"] if r.get("character")})}}
        c["char_sel"].options = opts
        if state["char_filter"] not in opts:
            state["char_filter"] = "all"
            c["char_sel"].value = "all"
        c["char_sel"].update()

    def _apply_filters(reset_idx: bool = False) -> None:
        st = compute_ledger_stats(state["rows"])
        c["stats_label"].text = (
            f"전체 {st['total']} | 완료 {st['labeled']} (맞음 {st['pos']} / 틀림 {st['neg']} / 애매 {st['ambiguous']}) "
            f"| 미라벨 {st['unlabeled']} | Case A {st['case_a']}"
        )
        state["filtered"] = filter_ledger_rows(
            state["rows"], status_filter=state["status_filter"],
            route_filter=state["route_filter"], char_filter=state["char_filter"],
        )
        state["idx"] = 0 if (reset_idx or not state["filtered"]) else max(0, min(state["idx"], len(state["filtered"]) - 1))
        _render_ledger_stage(c["stage"], state)

    def _label_current(label_val: int) -> None:
        items = state["filtered"]
        if not items:
            return
        row = items[state["idx"]]
        fp = str(c["fp_select"].value or "side") if label_val == 0 else None
        updated = update_candidate_label(Path(state["ledger_path"]), row["candidate_id"], label_val, fp)
        row["label"], row["fp_type"] = updated["label"], updated["fp_type"]
        if state["status_filter"] != "unlabeled" and state["idx"] + 1 < len(items):
            state["idx"] += 1
        _apply_filters(reset_idx=False)

    def _move(delta: int) -> None:
        if state["filtered"]:
            state["idx"] = max(0, min(state["idx"] + delta, len(state["filtered"]) - 1))
            _render_ledger_stage(c["stage"], state)

    def _reload() -> None:
        state["ledger_path"] = str(c["path_input"].value or DEFAULT_LEDGER_PATH).strip()
        state["rows"] = load_ledger(Path(state["ledger_path"]))
        _refresh_chars()
        _apply_filters(reset_idx=True)

    c["status_sel"].on_value_change(lambda e: (state.__setitem__("status_filter", e.value), _apply_filters(True)))
    c["route_sel"].on_value_change(lambda e: (state.__setitem__("route_filter", e.value), _apply_filters(True)))
    c["char_sel"].on_value_change(lambda e: (state.__setitem__("char_filter", e.value), _apply_filters(True)))
    c["reload_btn"].on_click(_reload)
    c["prev_btn"].on_click(lambda: _move(-1))
    c["next_btn"].on_click(lambda: _move(1))
    c["btn_pos"].on_click(lambda: _label_current(1))
    c["btn_neg"].on_click(lambda: _label_current(0))
    c["btn_amb"].on_click(lambda: _label_current(-1))

    def _on_key(e: Any) -> None:
        if not e.action.keydown or e.action.repeat:
            return
        actions = {"1": lambda: _label_current(1), "2": lambda: _label_current(0), "3": lambda: _label_current(-1),
                   "ArrowLeft": lambda: _move(-1), "ArrowRight": lambda: _move(1)}
        fn = actions.get(str(e.key))
        if fn:
            fn()

    ui.keyboard(on_key=_on_key)
    _refresh_chars()
    _apply_filters(reset_idx=True)
