"""
tests/test_gui_job_resume_and_labels.py
옛 이미지와 번호가 겹치는 팩 작품의 누락·감사·복원, 그리고 배치 이어 하기·일시정지·부분 중단 검증.
"""

from __future__ import annotations

from pathlib import Path
import threading
import time

import pytest

from plepa_engine.models import GenerationResult, GenerationTarget
from plepa_engine.services import asset_label_match as alm
from plepa_engine.services import batch_estimate, job_manager, job_resume
from plepa_engine.services.asset_helpers import (
    build_character_audit_summary,
    restore_file_from_origin,
    scan_character_assets,
)
from plepa_engine.services.generation.prefetch import should_overwrite
from plepa_engine.services.generation_service import GenerationParams
from plepa_gui.pages.gallery_parts.filter_logic import resolve_visible_matrix_codes
from plepa_gui.pages.gallery_parts.html_grid import build_matrix_html


def _write(path: Path, data: bytes = b"x") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# ── 옛 이미지 구분 ─────────────────────────────────────────────

def test_old_image_with_same_code_is_not_counted_as_done(tmp_path):
    assets, origin = tmp_path / "dom", tmp_path / "dom_origin"
    _write(assets / "01" / "dom_001_옛포즈.webp")
    _write(assets / "01" / "dom_002_새_포즈.webp")
    _write(assets / "01" / "dom_003.webp")  # 이름 없는 파일은 대조할 수 없으므로 완료로 본다
    labels = {"001": "새 이름", "002": "새 포즈", "003": "아무 이름", "004": "없음"}

    items = scan_character_assets(assets, origin, "dom", labels=labels)
    assert alm.current_codes(items) == {"002", "003"}
    assert {i["code"] for i in items} == {"001", "002", "003"}  # 옛 이미지도 목록에는 남는다
    assert alm.current_codes(scan_character_assets(assets, origin, "dom")) == {"001", "002", "003"}

    char = type("C", (), {"prefix": "dom", "name": "돔", "gender": "female"})()
    report = build_character_audit_summary(char, ["001", "002", "003", "004"], items, {})
    assert report["present_count"] == 2
    assert report["missing_codes"] == ["001", "004"]


def test_punctuation_only_difference_is_the_same_pose():
    assert alm.label_matches("적자·재료_소진_시무룩_4k", "적자 재료 소진 시무룩")
    assert not alm.label_matches("기준컷_전신", "기준컷_상반신")


def test_current_image_wins_over_old_one_regardless_of_order(tmp_path):
    assets = tmp_path / "dom"
    _write(assets / "dom_001_가.webp")
    _write(assets / "dom_001_하.webp")
    for current in ("가", "하"):
        (item,) = scan_character_assets(assets, tmp_path / "o", "dom", labels={"001": current})
        assert not item["stale"] and item["label"] == current


def test_restore_never_uses_origin_of_another_pose(tmp_path):
    assets, origin = tmp_path / "dom", tmp_path / "dom_origin"
    new = _write(assets / "01" / "dom_001_새.webp", b"new")
    _write(origin / "01" / "dom_001_가옛것.webp", b"old")
    assert restore_file_from_origin(origin, assets, "dom", "001", "01", file_name=new.name, pose_label="새") is False
    assert new.read_bytes() == b"new"

    _write(origin / "01" / "dom_001_새.webp", b"origin-new")
    assert restore_file_from_origin(origin, assets, "dom", "001", "01", file_name=new.name, pose_label="새") is True
    assert new.read_bytes() == b"origin-new"


def test_gallery_scope_passes_blocked_codes_to_the_matrix():
    from plepa_gui.pages.gallery_parts.data_helpers import get_roster_gallery_pose_scope

    scope = get_roster_gallery_pose_scope("campus")
    assert set(scope["blocked_codes_by_char"]) == set(scope["char_names"])


def test_matrix_shows_not_applicable_and_missing_filter_skips_it():
    rows = [{"prefix": "dom", "variant_key": "", "variant_desc": "", "cells": {}}]
    blocked = {"dom": {"351"}}
    html, _, _ = build_matrix_html(
        rows=rows, codes=["001", "351"], all_poses={}, char_names={}, code_mtime_map={}, sort_mode="code_asc",
        pinned_codes=[], retouched_versions={}, blocked_codes=blocked,
    )
    assert html.count("대상 아님") == 1 and html.count("미생성") == 1
    assert resolve_visible_matrix_codes(["001", "351"], rows, {"status_filter": "missing"}, blocked) == ["001"]


# ── 이어 하기·일시정지·부분 중단 ───────────────────────────────

def _result(code: str, ok: bool) -> GenerationResult:
    target = GenerationTarget(
        code=code, section="", label=code, assembled_prompt="", is_nude=False,
        output_filename=f"dom_{code}.webp", character_prefix="dom",
    )
    return GenerationResult(target=target, success=ok, error_message=None if ok else "boom")


class _FakeService:
    """포즈 표현식의 코드마다 결과를 하나씩 내는 가짜 생성기."""

    def __init__(self, fail=lambda code: False, gate=None):
        self.fail, self.gate, self.runs, self.codes = fail, gate, [], []

    def run_batch(self, params, on_progress=None, is_cancelled=None, quiet=True):
        self.runs.append(params)
        codes, out = params.pose_expr.split(","), []
        for i, code in enumerate(codes, 1):
            if is_cancelled():
                break
            if self.gate is not None:
                self.gate.wait(5)
            self.codes.append(code)
            res = _result(code, not self.fail(code))
            out.append(res)
            on_progress(i, len(codes), res)
        return out


def _wait(mgr, cond=lambda m: not m.is_running):
    end = time.time() + 5
    while not cond(mgr):
        assert time.time() < end, "작업이 끝나지 않았습니다"
        time.sleep(0.01)


def _params(pose: str, **kw) -> GenerationParams:
    return GenerationParams(character_expr="dom", pose_expr=pose, roster="spy", **kw)


@pytest.fixture
def manager(tmp_path):
    mgr = job_manager.GlobalJobManager()
    mgr.enable_persistence(tmp_path / "queue.json")
    return mgr


def test_queue_survives_restart_and_waits_for_the_user(manager, tmp_path, monkeypatch):
    gate = threading.Event()
    monkeypatch.setattr(job_manager, "default_generation_service", _FakeService(gate=gate))
    manager.enqueue_job(_params("001,002"), label="첫째")
    manager.enqueue_job(_params("003"), label="둘째")
    manager.enqueue_job(_params("004", dry_run=True), label="미리보기")
    saved = tmp_path / "copy.json"
    saved.write_bytes((tmp_path / "queue.json").read_bytes())  # 이 순간 GUI가 꺼졌다고 가정
    gate.set()
    _wait(manager)
    assert job_resume.load_entries(tmp_path / "queue.json") == []

    fresh = job_manager.GlobalJobManager()
    svc = _FakeService()
    monkeypatch.setattr(job_manager, "default_generation_service", svc)
    assert fresh.enable_persistence(saved) == 2
    assert not fresh.is_running and [j["label"] for j in fresh.get_status()["resumable_jobs"]] == ["첫째", "둘째"]
    assert fresh.resume_jobs() == 2
    _wait(fresh)
    assert svc.codes == ["001", "002", "003"]
    assert fresh.get_status()["resumable_jobs"] == []


def test_pauses_when_comfy_is_down_and_keeps_everything(manager, monkeypatch):
    svc = _FakeService(fail=lambda c: True)
    monkeypatch.setattr(job_manager, "default_generation_service", svc)
    monkeypatch.setattr(job_resume, "comfy_reachable", lambda: False)
    gate = svc.gate = threading.Event()
    manager.enqueue_job(_params(",".join(f"{i:03d}" for i in range(20))), label="가")
    manager.enqueue_job(_params("900"), label="나")
    gate.set()
    _wait(manager)
    status = manager.get_status()
    assert len(svc.codes) == job_resume.OFFLINE_FAIL_LIMIT
    assert [j["label"] for j in status["resumable_jobs"]] == ["가", "나"]
    assert "ComfyUI" in status["pause_reason"] and status["job_history"][-1]["status"] == "paused"

    svc.fail = lambda c: False
    manager.resume_jobs()
    _wait(manager)
    assert svc.codes[-1] == "900" and manager.get_status()["resumable_jobs"] == []


def test_scattered_failures_do_not_pause(manager, monkeypatch):
    svc = _FakeService(fail=lambda c: int(c) % 2 == 0)
    monkeypatch.setattr(job_manager, "default_generation_service", svc)
    monkeypatch.setattr(job_resume, "comfy_reachable", lambda: False)
    manager.enqueue_job(_params(",".join(f"{i:03d}" for i in range(20))))
    _wait(manager)
    assert len(svc.codes) == 20 and not manager.get_status()["resumable_jobs"]


def test_connection_error_pauses_instead_of_failing_whole_queue(manager, monkeypatch):
    class Down:
        def run_batch(self, **kw):
            time.sleep(0.05)
            raise ConnectionError("off")

    monkeypatch.setattr(job_manager, "default_generation_service", Down())
    manager.enqueue_job(_params("001"), label="가")
    manager.enqueue_job(_params("002"), label="나")
    _wait(manager)
    assert [j["label"] for j in manager.get_status()["resumable_jobs"]] == ["가", "나"]


@pytest.mark.parametrize("include_queue, expected", [(False, ["001", "003"]), (True, ["001"])])
def test_stop_this_job_or_everything(manager, monkeypatch, include_queue, expected):
    gate = threading.Event()
    svc = _FakeService(gate=gate)
    monkeypatch.setattr(job_manager, "default_generation_service", svc)
    manager.enqueue_job(_params("001,002"))
    manager.enqueue_job(_params("003"))
    _wait(manager, lambda m: bool(svc.runs))
    time.sleep(0.05)
    manager.cancel_job(include_queue=include_queue)
    gate.set()
    _wait(manager)
    assert svc.codes == expected
    assert not manager.get_status()["resumable_jobs"]


def test_resumed_overwrite_keeps_images_already_remade(tmp_path):
    img = _write(tmp_path / "a.webp")
    entry = job_resume.make_entry(_params("001", overwrite=True), "x", img.stat().st_mtime - 10)
    params = job_resume.entry_to_params(entry)
    assert should_overwrite(params, img) is False  # 작업 시작 뒤에 이미 새로 만든 파일
    entry["started_at"] = img.stat().st_mtime + 10
    assert should_overwrite(job_resume.entry_to_params(entry), img) is True
    assert should_overwrite(_params("001", overwrite=True), img) is True


def test_broken_state_file_is_ignored(tmp_path):
    bad = _write(tmp_path / "queue.json", b"{not json")
    assert job_manager.GlobalJobManager().enable_persistence(bad) == 0


# ── 시작 확인·기록 저장·작품 기억 ──────────────────────────────

def test_duration_text_and_average():
    assert batch_estimate.format_duration(1430 * 40) == "약 15시간 53분"
    assert batch_estimate.format_duration(90) == "약 2분"
    assert batch_estimate.average_seconds([{"duration_sec": 0.0}]) == batch_estimate.DEFAULT_SEC_PER_IMAGE
    assert batch_estimate.average_seconds([{"duration_sec": 0.0}, {"duration_sec": 20}, {"duration_sec": 30}]) == 25


def test_manifest_is_saved_every_n_images_and_after_interruption(monkeypatch, tmp_path):
    from plepa_engine.services import generation_service as gs

    saved = []
    svc = gs.default_generation_service
    monkeypatch.setattr(gs, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(type(svc), "_save_batch_manifest", lambda self, o, c, r, p, results: saved.append(len(results)))
    char = next(c for _, c, _ in svc.char_svc.list_characters(roster="campus"))
    codes = ",".join(f"{i:03d}" for i in range(20))
    done = []
    svc.run_batch(
        GenerationParams(character_expr=char.prefix, pose_expr=codes, roster="campus", dry_run=True),
        on_progress=lambda c, t, r: done.append(c), is_cancelled=lambda: len(done) >= 13, quiet=True,
    )
    assert saved == [gs.MANIFEST_SAVE_EVERY, 3]


def test_last_chosen_roster_is_remembered(monkeypatch, tmp_path):
    import plepa_gui.components.header as hdr

    store = {}
    fake = type("Cfg", (), {"get_config": lambda s: dict(store), "save_config": lambda s, d: store.update(d)})()
    monkeypatch.setattr(hdr, "default_config_service", fake)
    monkeypatch.setattr(hdr, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(hdr, "_ACTIVE_ROSTER", {"value": "", "manual": False, "ts": 0.0, "remember": False})
    (tmp_path / "spy" / "characters").mkdir(parents=True)

    hdr.set_active_roster("spy")
    assert store == {}  # 서버가 아닌 곳(테스트·스크립트)에서는 저장하지 않는다
    hdr.enable_roster_memory()
    hdr.set_active_roster("spy")
    assert store == {"last_roster": "spy"}
    hdr._ACTIVE_ROSTER.update({"value": "", "manual": False, "ts": 0.0})
    hdr.enable_roster_memory()
    assert hdr.get_active_roster() == "spy"


# ── 배치 생성 미리보기 깜빡임 ──────────────────────────────────

def test_live_preview_url_changes_only_when_the_image_changes(tmp_path, monkeypatch):
    """화면은 0.8초마다 갱신되므로, 같은 그림의 주소가 매번 바뀌면 계속 다시 받아 깜빡인다."""
    from collections import defaultdict
    import os
    from unittest.mock import MagicMock

    from plepa_gui.pages import generate_sections as sections

    image = _write(tmp_path / "w" / "assets" / "a_001.webp")
    status = {
        "is_running": False, "current": 1, "total": 1, "percentage": 1.0, "current_msg": "", "logs": [],
        "latest_result": {"image_path": str(image), "code": "001", "label": "x", "seed": 1,
                          "filename": image.name, "duration_sec": 1.0, "timestamp": "00:00:00"},
    }
    monkeypatch.setattr(sections, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(sections, "global_job_manager", MagicMock(get_status=lambda: status))
    clock = iter(range(1000, 2000))
    monkeypatch.setattr(time, "time", lambda: next(clock))
    table = defaultdict(MagicMock)

    def shown_url() -> str:
        sections.sync_generate_status_widgets(table, 0)
        return table["preview_img"].set_source.call_args.args[0]

    first = shown_url()
    assert shown_url() == first
    os.utime(image, ns=(10**18, 10**18))
    assert shown_url() != first
