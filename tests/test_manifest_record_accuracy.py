"""
tests/test_manifest_record_accuracy.py
매니페스트 기록 정확성 회귀 테스트: 새 이미지가 없으면 시드·QC·회차 기록이 바뀌지 않아야 합니다.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from plepa_engine.models import GenerationResult, GenerationTarget
from plepa_engine.services.generation.manifest import save_batch_manifest_atomic
from plepa_engine.services.generation.qc_attempts import RETRY_SEED_STRIDE, ROUND_ATTEMPT_SPAN
from plepa_engine.services.generation_service import GenerationParams, default_generation_service

KEYS = ("seed", "qc_passed", "qc_reason", "regen_round")


@pytest.fixture()
def lab(tmp_path):
    class Lab:
        @staticmethod
        def path():
            return next(tmp_path.rglob("_batch_manifest.json"))

        def run(self, **kw):
            params = GenerationParams(
                character_expr="aya", pose_expr="000", roster="campus", mock=True, out_dir=str(tmp_path), **kw
            )
            default_generation_service.run_batch(params, quiet=True)
            return self.item()

        def item(self):
            return json.loads(self.path().read_text(encoding="utf-8"))["items"][0]

        def edit(self, **kw):
            data = json.loads(self.path().read_text(encoding="utf-8"))
            data["items"][0].update(kw)
            self.path().write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    return Lab()


def _pick(item):
    return {k: item[k] for k in KEYS}


def test_skipped_run_keeps_seed(lab):
    first = lab.run()
    second = lab.run()
    assert _pick(second) == _pick(first) and second["skipped"] is True
    assert second["assembled_prompt"] == first["assembled_prompt"]


def test_skipped_run_keeps_qc_failure(lab):
    lab.run()
    lab.edit(qc_passed=False, qc_reason="손 증식", regen_round=2)
    before = _pick(lab.item())
    assert _pick(lab.run(retry_qc_failed=False)) == before


def test_preserved_file_without_record_has_unknown_seed(lab):
    lab.run()
    lab.path().unlink()
    assert lab.run()["seed"] is None


def test_reuse_seed_shifts_once_per_regeneration_only(lab):
    step = ROUND_ATTEMPT_SPAN * RETRY_SEED_STRIDE
    base = 12345
    lab.run()
    lab.edit(seed=base, qc_passed=False)
    assert lab.run(reuse_seed=True)["seed"] == base + step
    assert lab.run(reuse_seed=True)["seed"] == base + step
    assert lab.run(reuse_seed=True, overwrite=True)["seed"] == base + step
    lab.edit(qc_passed=False)
    again = lab.run(reuse_seed=True)
    assert again["seed"] == base + 2 * step and again["regen_round"] == 2


def test_failed_regeneration_keeps_previous_record(lab):
    lab.run()
    lab.edit(seed=777, qc_passed=False, qc_reason="얼굴", regen_round=1)
    result = GenerationResult(
        target=GenerationTarget(code="000", section="emotions", label="평상", assembled_prompt="p", is_nude=False, output_filename="aya_000.webp", seed=999, regen_round=2),
        success=False, error_message="ComfyUI down",
    )
    char = SimpleNamespace(prefix="aya", name="aya")
    save_batch_manifest_atomic(lab.path().parent, char, "campus", SimpleNamespace(engine="sdxl"), [result])
    item = lab.item()
    assert _pick(item) == {"seed": 777, "qc_passed": False, "qc_reason": "얼굴", "regen_round": 1}
    assert item["success"] is False and item["error_message"] == "ComfyUI down"
