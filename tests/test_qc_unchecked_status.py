"""
tests/test_qc_unchecked_status.py
QC 검사를 끝내지 못한 이미지가 합격이 아니라 '미검사'로 기록되는지 검증하는 회귀 테스트.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from PIL import Image

import plepa_engine.qa_validator as qa
from plepa_engine.models import GenerationResult, GenerationTarget
from plepa_engine.reporter import print_batch_summary, print_overall_batch_summary
from plepa_engine.services.generation.manifest import load_manifest_state, save_batch_manifest_atomic
from plepa_engine.services.generation.qc_runner import QC_DISABLED_REASON, execute_comfy_with_qc
from plepa_engine.services.health_checks_ops import run_stage_7_auto_qc_manifest

_BYPASS = (True, "", {"qc_bypassed": True, "error": "모델 로드 실패"})
_OK = (True, "", {})
_HAND = (False, "1인 씬 손 증식(3개 이상) 감지 (손: 3개)", {})


def _target(code="001"):
    return GenerationTarget(
        code=code, section="emotions", label="테스트", assembled_prompt="",
        is_nude=False, output_filename=f"t_{code}.png", seed=42,
    )


def _run(tmp_path, outcomes, auto_qc=True, max_retries=2):
    """outcomes를 검사 호출 순서대로 소비하고 (결과, 생성 횟수, 남은 outcomes)를 반환합니다."""
    queue, generated = list(outcomes), []

    def _validate(image, **kwargs):
        out = queue.pop(0)
        if isinstance(out, Exception):
            raise out
        return out

    def _generate(workflow, output_path, **kw):
        generated.append(output_path)
        Image.new("RGB", (16, 16)).save(output_path, "PNG")

    pose = SimpleNamespace(
        mob_tier=0, prompt="", partner_pos="", mob_shadow=False, label="테스트",
        is_solo_scene=True, is_two_person=False, is_offscreen_partner=False,
    )
    item = SimpleNamespace(
        code="001", pose=pose, out_path=tmp_path / "t_001.png", target=_target(),
        workflow={"3": {"inputs": {"seed": 42}}}, prefetched_prompt_id=None,
    )
    res = execute_comfy_with_qc(
        client=SimpleNamespace(generate_image=_generate), item=item, char=SimpleNamespace(gender="female"),
        params=SimpleNamespace(auto_qc=auto_qc, max_retries=max_retries, prompt_alert_threshold=99),
        validate_fn=_validate, quiet=True,
    )
    return res, len(generated), queue


def test_validator_reports_missing_detector(monkeypatch):
    monkeypatch.setattr(qa, "HAS_IMGUTILS", False)
    _, _, metrics = qa.validate_generated_image(Image.new("RGB", (64, 64)))
    assert metrics["qc_bypassed"] is True and "imgutils" in metrics["error"]


def test_validator_reports_unreadable_file(tmp_path):
    bad = tmp_path / "bad.webp"
    bad.write_bytes(b"not an image")
    _, _, metrics = qa.validate_generated_image(bad)
    if qa.HAS_IMGUTILS:
        assert metrics["qc_bypassed"] is True and metrics["error"]


@pytest.mark.parametrize("failure", [_BYPASS, RuntimeError("모델 로드 실패")])
def test_failed_check_is_unchecked_without_regeneration(tmp_path, failure):
    res, generated, _ = _run(tmp_path, [failure, failure])
    assert res.success and res.qc_passed is None
    assert "모델 로드 실패" in res.qc_reason
    assert generated == 1


def test_transient_check_error_recovers(tmp_path):
    res, generated, rest = _run(tmp_path, [_BYPASS, _OK])
    assert res.qc_passed is True and res.qc_reason is None
    assert generated == 1 and not rest


def test_unchecked_retry_after_defect_is_not_a_pass(tmp_path):
    res, generated, _ = _run(tmp_path, [_HAND, _BYPASS, _BYPASS])
    assert res.qc_passed is None and generated == 2


def test_auto_qc_off_is_not_a_pass(tmp_path):
    res, _, _ = _run(tmp_path, [], auto_qc=False)
    assert res.qc_passed is None and res.qc_reason == QC_DISABLED_REASON


def test_manifest_separates_unchecked_from_defects(tmp_path):
    results = [
        GenerationResult(target=_target("001"), success=True),
        GenerationResult(target=_target("002"), success=True, qc_passed=False, qc_reason="손 증식"),
        GenerationResult(target=_target("003"), success=True, qc_passed=None, qc_reason="QC 검사 실패: x"),
        GenerationResult(target=_target("004"), success=True, skipped=True),
    ]
    char = SimpleNamespace(prefix="t", name="테스트")
    save_batch_manifest_atomic(tmp_path, char, "campus", SimpleNamespace(engine="sdxl"), results)
    data = json.loads((tmp_path / "_batch_manifest.json").read_text(encoding="utf-8"))
    assert [i["qc_passed"] for i in data["items"]] == [True, False, None, None]
    assert (data["qc_defect_count"], data["qc_unchecked_count"]) == (1, 2)
    assert load_manifest_state(tmp_path)[1] == {"002"}


def test_summaries_do_not_claim_all_passed(tmp_path, capsys):
    ok = GenerationResult(target=_target("001"), success=True)
    unchecked = GenerationResult(target=_target("002"), success=True, qc_passed=None, qc_reason="QC 검사 실패: x")
    skipped = GenerationResult(target=_target("003"), success=True, skipped=True)
    print_batch_summary("t", [ok, unchecked, skipped], tmp_path, 1.0)
    print_overall_batch_summary([ok, unchecked, skipped], 1.0)
    out = capsys.readouterr().out
    assert "전수 정상 합격" not in out and "100% 정상" not in out
    assert "미검사: 1개" in out and "QC 검사 실패: x: 1개" in out
    assert "정상: 1개, QC 결함 경고: 0개" in out


def test_health_check_warns_when_qc_cannot_run():
    res = run_stage_7_auto_qc_manifest(lambda *a, **kw: _BYPASS)
    assert res.status in ("WARN", "FAIL") and "모델 로드 실패" in res.message
