"""
tests/test_qc_retry_best_attempt.py
Auto-QC 재시도 루프의 결정론적 재시도 시드 및 최선 시도 보존 회귀 테스트.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import List, Optional

from PIL import Image

from plepa_engine.models import GenerationTarget
from plepa_engine.services.generation.qc_attempts import (
    best_attempt_path,
    derive_retry_seed,
    score_qc_result,
)
from plepa_engine.services.generation.qc_runner import execute_comfy_with_qc

_HAND_FAIL = "1인 씬 손 증식(3개 이상) 감지 (손: 3개)"
_PERSON_FAIL = "1인 씬 인원 초과 감지 (인원: 2명)"
_HEAD_FAIL = "1인 씬 머리 초과 감지 (인원: 1명, 머리: 2개)"
_VANISH_FAIL = "피사체 증발/구도 붕괴 감지 (인원 미검출)"
_COLORS = [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)]


class _FakeClient:
    def __init__(self) -> None:
        self.seeds: List[int] = []

    def generate_image(self, workflow, output_path):
        self.seeds.append(workflow["3"]["inputs"]["seed"])
        color = _COLORS[(len(self.seeds) - 1) % len(_COLORS)]
        Image.new("RGB", (16, 16), color).save(output_path, "PNG")
        return output_path


def _make_item(tmp_path: Path, seed: Optional[int] = 4242):
    pose = SimpleNamespace(
        mob_tier=0, prompt="", partner_pos="", mob_shadow=False, label="테스트",
        is_solo_scene=True, is_two_person=False, is_offscreen_partner=False,
    )
    target = GenerationTarget(
        code="001", section="emotions", label="테스트", assembled_prompt="",
        is_nude=False, output_filename="t_001.png", seed=seed,
    )
    workflow = {"3": {"class_type": "KSampler", "inputs": {"seed": seed if seed is not None else 7}}}
    return SimpleNamespace(
        code="001", pose=pose, out_path=tmp_path / "t_001.png", workflow=workflow, target=target,
        prefetched_prompt_id=None,
    )


def _run(tmp_path: Path, reasons: List[str], max_retries: int, seed: Optional[int] = 4242):
    item = _make_item(tmp_path, seed)
    client = _FakeClient()
    queue = list(reasons)

    def _validate(image, **kwargs):
        reason = queue.pop(0)
        return (not reason), reason, {}

    params = SimpleNamespace(auto_qc=True, max_retries=max_retries, prompt_alert_threshold=99)
    res = execute_comfy_with_qc(
        client=client, item=item, char=SimpleNamespace(gender="female"),
        params=params, validate_fn=_validate, quiet=True,
    )
    return item, client, res


def _pixel(path: Path):
    with Image.open(path) as im:
        return im.convert("RGB").getpixel((0, 0))


def test_derive_retry_seed_is_deterministic_and_distinct():
    assert derive_retry_seed(4242, 0) == 4242
    seeds = [derive_retry_seed(4242, a) for a in range(5)]
    assert len(set(seeds)) == 5
    assert seeds == [derive_retry_seed(4242, a) for a in range(5)]
    assert all(0 < s < 2**63 for s in seeds)


def test_score_ranks_later_stage_failures_higher():
    assert score_qc_result(None) > score_qc_result(_HAND_FAIL) > score_qc_result(_HEAD_FAIL)
    assert score_qc_result(_HEAD_FAIL) > score_qc_result(_PERSON_FAIL) > score_qc_result(_VANISH_FAIL)


def test_retry_seeds_are_reproducible_across_runs(tmp_path):
    for sub in ("a", "b"):
        (tmp_path / sub).mkdir()
    _, c1, _ = _run(tmp_path / "a", [_PERSON_FAIL] * 3, max_retries=2)
    _, c2, _ = _run(tmp_path / "b", [_PERSON_FAIL] * 3, max_retries=2)
    assert c1.seeds == c2.seeds == [derive_retry_seed(4242, a) for a in range(3)]


def test_best_attempt_restored_when_all_attempts_fail(tmp_path):
    item, client, res = _run(tmp_path, [_HAND_FAIL, _PERSON_FAIL, _VANISH_FAIL], max_retries=2)
    assert res.success and not res.qc_passed
    assert res.qc_reason == _HAND_FAIL
    assert item.target.seed == client.seeds[0]
    assert _pixel(item.out_path) == _COLORS[0]
    assert not best_attempt_path(item.out_path).exists()


def test_final_attempt_kept_when_it_is_best(tmp_path):
    item, client, res = _run(tmp_path, [_PERSON_FAIL, _HEAD_FAIL, _HAND_FAIL], max_retries=2)
    assert res.qc_reason == _HAND_FAIL
    assert item.target.seed == client.seeds[2]
    assert _pixel(item.out_path) == _COLORS[2]
    assert not best_attempt_path(item.out_path).exists()


def test_passing_attempt_stops_loop_and_cleans_temp(tmp_path):
    item, client, res = _run(tmp_path, [_HAND_FAIL, ""], max_retries=3)
    assert res.qc_passed and res.retries == 1
    assert len(client.seeds) == 2
    assert _pixel(item.out_path) == _COLORS[1]
    assert not best_attempt_path(item.out_path).exists()


def _run_colors(tmp_path: Path, monkeypatch, per_attempt: List[List[str]]):
    from plepa_engine.services.generation import qc_runner

    item, client, calls = _make_item(tmp_path), _FakeClient(), iter(per_attempt)
    monkeypatch.setattr(qc_runner, "_collect_tag_warnings", lambda *_a, **_k: next(calls, per_attempt[-1]))
    params = SimpleNamespace(auto_qc=True, max_retries=3, prompt_alert_threshold=9, strict_censor_qc=False, censor_targets="")
    result = execute_comfy_with_qc(
        client=client, item=item, char=SimpleNamespace(prefix="t", gender="female"), params=params,
        validate_fn=lambda **_k: (True, None, {}), quiet=True,
    )
    return result, client


def test_color_mismatch_rerolls_until_color_matches(tmp_path, monkeypatch):
    wrong = ["의상: 가디건 색이 초록색이 아니라 빨간색으로 보임"]
    result, client = _run_colors(tmp_path, monkeypatch, [wrong, []])
    assert len(client.seeds) == 2 and result.qc_passed is True and result.qc_warnings == []


def test_color_mismatch_stops_after_limit_and_stays_a_warning(tmp_path, monkeypatch):
    wrong = ["의상: 가디건 색이 초록색이 아니라 빨간색으로 보임"]
    result, client = _run_colors(tmp_path, monkeypatch, [wrong])
    assert len(client.seeds) == 3 and result.qc_passed is True and result.qc_warnings == wrong
