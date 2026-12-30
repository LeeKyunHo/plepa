"""
tests/test_comfy_prefetch.py
ComfyUI 대기열 선제출(Prefetch) 파이프라이닝 회귀 테스트:
전송 계층 이벤트 보관(stash), 작업 항목 선제출 순서·취소, QC 러너의 prompt_id 소비를 검증합니다.
"""

from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from typing import Dict, List
from unittest.mock import MagicMock

import pytest

from plepa_engine.comfy_transport import wait_for_generation_result
from plepa_engine.models import GenerationTarget
from plepa_engine.services.generation.prefetch import (
    client_supports_prefetch,
    iter_pose_work_items,
    will_reach_comfy,
)
from plepa_engine.services.generation.prepare import PoseWorkItem
from plepa_engine.services.generation.qc_runner import execute_comfy_with_qc


class _Err(Exception):
    pass


class _FakeWS:
    def __init__(self, messages: List[dict]):
        self.messages = [json.dumps(m) for m in messages]
        self.recv_calls = 0

    def recv(self):
        self.recv_calls += 1
        if not self.messages:
            raise AssertionError("수신할 메시지가 더 없습니다")
        return self.messages.pop(0)

    def close(self):
        pass


def _executed(pid: str, name: str) -> dict:
    return {"type": "executed", "data": {"prompt_id": pid, "output": {"images": [{"filename": name}]}}}


def _wait(ws, pid, stash):
    return wait_for_generation_result(
        ws=ws, base_url="http://x", ws_url="ws://x", client_id="c", prompt_id=pid,
        timeout_sec=5.0, progress_cb=None, is_shared=True, set_shared_ws=lambda _w: None,
        ws_mod=SimpleNamespace(), error_cls=_Err, stash=stash,
    )


def test_foreign_completion_is_stashed_and_returned_without_recv():
    ws = _FakeWS([_executed("B", "b.png"), _executed("A", "a.png")])
    stash: Dict[str, tuple] = {}
    assert _wait(ws, "A", stash) == {"filename": "a.png"}
    assert "B" in stash
    calls_before = ws.recv_calls
    assert _wait(ws, "B", stash) == {"filename": "b.png"}
    assert ws.recv_calls == calls_before and "B" not in stash


def test_foreign_execution_error_is_raised_when_awaited():
    err = {"type": "execution_error", "data": {"prompt_id": "B", "exception_message": "OOM"}}
    ws = _FakeWS([err, _executed("A", "a.png")])
    stash: Dict[str, tuple] = {}
    assert _wait(ws, "A", stash) == {"filename": "a.png"}
    with pytest.raises(_Err, match="OOM"):
        _wait(ws, "B", stash)


def test_foreign_progress_is_not_reported():
    seen = []
    ws = _FakeWS([
        {"type": "progress", "data": {"prompt_id": "B", "value": 9, "max": 28}},
        {"type": "progress", "data": {"prompt_id": "A", "value": 3, "max": 28}},
        _executed("A", "a.png"),
    ])
    wait_for_generation_result(
        ws=ws, base_url="http://x", ws_url="ws://x", client_id="c", prompt_id="A",
        timeout_sec=5.0, progress_cb=lambda v, m, n: seen.append(v), is_shared=True,
        set_shared_ws=lambda _w: None, ws_mod=SimpleNamespace(), error_cls=_Err, stash={},
    )
    assert seen == [3]


class _PrefetchClient:
    def __init__(self):
        self.log: List[str] = []
        self.cancelled: List[str] = []

    def can_prefetch(self):
        return True

    def submit_prefetch(self, workflow):
        self.log.append(f"submit:{workflow['code']}")
        return f"pid-{workflow['code']}"

    def cancel_prompts(self, ids):
        self.cancelled.extend(ids)
        return True


def _params(**kw):
    base = dict(dry_run=False, mock=False, overwrite=False, retry_qc_failed=False)
    base.update(kw)
    return SimpleNamespace(**base)


def _item(tmp_path: Path, code: str) -> PoseWorkItem:
    target = GenerationTarget(
        code=code, section="emotions", label=code, assembled_prompt="", is_nude=False,
        output_filename=f"t_{code}.webp", seed=1,
    )
    return PoseWorkItem(
        code=code, pose=SimpleNamespace(), out_path=tmp_path / f"t_{code}.webp",
        legacy_path=tmp_path / "legacy" / f"t_{code}.webp", sub_out_dir=tmp_path, sub_origin_dir=tmp_path,
        is_nude=False, workflow={"code": code}, target=target, header_line=f"#{code}",
    )


def _iter(tmp_path, client, codes, params=None):
    return iter_pose_work_items(
        char_codes=codes, build_item=lambda idx, code, q: _item(tmp_path, code), client=client,
        enabled=True, existing_manifest_qc_failed=set(), params=params or _params(), quiet=True,
    )


def test_current_and_next_are_queued_before_dispatch(tmp_path):
    client = _PrefetchClient()
    order = []
    for idx, item in _iter(tmp_path, client, ["000", "001", "002"]):
        order.append(list(client.log))
        assert item.prefetched_prompt_id == f"pid-{item.code}"
        item.prefetched_prompt_id = None  # 소비 시뮬레이션
    assert order[0] == ["submit:000", "submit:001"]
    assert order[1] == ["submit:000", "submit:001", "submit:002"]
    assert client.log.count("submit:001") == 1
    assert client.cancelled == []


def test_existing_files_are_not_prefetched(tmp_path):
    (tmp_path / "t_001.webp").write_bytes(b"x")
    client = _PrefetchClient()
    items = list(_iter(tmp_path, client, ["000", "001", "002"]))
    assert "submit:001" not in client.log
    assert items[1][1].prefetched_prompt_id is None
    assert not will_reach_comfy(items[1][1], set(), _params())
    assert will_reach_comfy(items[1][1], set(), _params(overwrite=True))


def test_early_stop_cancels_unconsumed_prefetch(tmp_path):
    client = _PrefetchClient()
    with closing(_iter(tmp_path, client, ["000", "001", "002"])) as it:
        for _idx, item in it:
            item.prefetched_prompt_id = None
            break
    assert client.cancelled == ["pid-001"]


def test_mock_clients_never_prefetch():
    assert client_supports_prefetch(MagicMock()) is False
    assert client_supports_prefetch(SimpleNamespace()) is False
    assert client_supports_prefetch(_PrefetchClient()) is True


def test_qc_runner_consumes_prompt_id_only_on_first_attempt(tmp_path):
    calls = []

    class _Client:
        def generate_image(self, workflow, output_path, prompt_id=None):
            calls.append(prompt_id)
            output_path.write_bytes(b"img")
            return output_path

    item = _item(tmp_path, "000")
    item.pose = SimpleNamespace(
        mob_tier=0, prompt="", partner_pos="", mob_shadow=False, label="t",
        is_solo_scene=True, is_two_person=False, is_offscreen_partner=False,
    )
    item.workflow = {"3": {"inputs": {"seed": 1}}}
    item.prefetched_prompt_id = "pid-000"
    reasons = ["1인 씬 인원 초과 감지 (인원: 2명)", ""]
    res = execute_comfy_with_qc(
        client=_Client(), item=item, char=SimpleNamespace(gender="female"),
        params=SimpleNamespace(auto_qc=True, max_retries=2, prompt_alert_threshold=99),
        validate_fn=lambda image, **kw: (not reasons[0], reasons.pop(0), {}), quiet=True,
    )
    assert res.qc_passed and calls == ["pid-000", None]
    assert item.prefetched_prompt_id is None


def test_regenerated_image_drops_stale_original(tmp_path, monkeypatch):
    """다시 뽑은 그림 옆에 옛 원본이 남으면 "원본 복원"이 다른 그림을 불러옵니다."""
    from plepa_engine.services.generation import runner

    item = _item(tmp_path, "000")
    item.sub_origin_dir = tmp_path / "x_origin" / "01_normal"
    item.sub_origin_dir.mkdir(parents=True)
    stale = item.sub_origin_dir / item.out_path.name
    stale.write_bytes(b"old")
    monkeypatch.setattr(runner, "handle_existing_or_legacy_item", lambda **k: None)
    outcome = {"success": False}
    monkeypatch.setattr(runner, "execute_comfy_with_qc", lambda **k: SimpleNamespace(**outcome))

    def run():
        runner.dispatch_pose_work_item(
            item=item, char=SimpleNamespace(), plan=SimpleNamespace(client=None), existing_manifest_qc_failed=set(),
            params=SimpleNamespace(dry_run=False, mock=False), validate_fn=None, quiet=True,
        )

    run()
    assert stale.exists(), "실패한 생성은 원본을 건드리지 않습니다."
    outcome["success"] = True
    run()
    assert not stale.exists()
