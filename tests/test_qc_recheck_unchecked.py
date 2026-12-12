"""
tests/test_qc_recheck_unchecked.py
미검사(qc_passed=null) 이미지를 다음 실행에서 새로 만들지 않고 다시 검사하는 기능의 회귀 테스트.
"""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

import pytest
from PIL import Image

from plepa_engine.models import GenerationResult, GenerationTarget
from plepa_engine.reporter import print_batch_summary, print_overall_batch_summary
from plepa_engine.services.generation.manifest import load_manifest_unchecked
from plepa_engine.services.generation_service import GenerationParams, GenerationService

_SVC = "plepa_engine.services.generation_service"
_OK = (True, "", {})
_BAD = (False, "1인 씬 손 증식(3개 이상) 감지 (손: 3개)", {})
_BYPASS = (True, "", {"qc_bypassed": True, "error": "모델 로드 실패"})


class _Lab:
    def __init__(self, root):
        self.root, self.generated, self.checked = root, 0, 0

    def run(self, outcome=_OK, **kw):
        lab = self
        lab.generated = lab.checked = 0

        class _Comfy:
            def __init__(self, host=""):
                pass

            def check_connection(self):
                return True

            def session(self):
                return MagicMock(__enter__=lambda s: s, __exit__=lambda s, *a: False)

            def generate_image(self, workflow, output_path, **_):
                lab.generated += 1
                Image.new("RGB", (32, 32)).save(output_path, "WEBP")

        def _validate(image, **_):
            lab.checked += 1
            return outcome

        base = dict(character_expr="aya", pose_expr="000", roster="campus", no_ref=True, max_retries=0, out_dir=str(self.root))
        with patch(f"{_SVC}.ComfyClient", _Comfy), patch(f"{_SVC}.validate_generated_image", side_effect=_validate):
            GenerationService().run_batch(GenerationParams(**{**base, **kw}), quiet=True)
        return self.item()

    def path(self):
        return next(self.root.rglob("_batch_manifest.json"))

    def item(self):
        return json.loads(self.path().read_text(encoding="utf-8"))["items"][0]

    def image(self):
        return next(self.root.rglob("aya_000*.webp"))


@pytest.fixture()
def lab(tmp_path):
    return _Lab(tmp_path)


def test_unchecked_image_is_rechecked_without_regeneration(lab):
    first = lab.run(_BYPASS)
    assert first["qc_passed"] is None
    before = lab.image().read_bytes()
    second = lab.run(_OK)
    assert (lab.generated, lab.checked) == (0, 1)
    assert second["qc_passed"] is True and second["qc_reason"] is None
    assert second["seed"] == first["seed"] and lab.image().read_bytes() == before
    lab.run(_OK)
    assert (lab.generated, lab.checked) == (0, 0)  # 판정이 채워지면 더 검사하지 않음


def test_still_unchecked_keeps_record(lab):
    first = lab.run(_BYPASS)
    second = lab.run((True, "", {"qc_bypassed": True, "error": "다른 오류"}))
    assert lab.generated == 0
    assert (second["qc_passed"], second["qc_reason"]) == (None, first["qc_reason"])
    assert load_manifest_unchecked(lab.path().parent) == {"000"}


def test_defect_found_after_check_failure_is_regenerated_next_run(lab):
    lab.run(_BYPASS)
    found = lab.run(_BAD)
    assert lab.generated == 0 and found["qc_passed"] is False and "qc_regen_hold" not in found
    fixed = lab.run(_OK)
    assert lab.generated == 1 and fixed["qc_passed"] is True


@pytest.mark.parametrize("kind", ["qc_off", "no_record"])
def test_defect_in_kept_image_is_never_auto_overwritten(lab, kind):
    lab.run(auto_qc=False)
    if kind == "no_record":
        lab.path().unlink()
        lab.run(_OK)
        assert lab.checked == 0
    before = lab.image().read_bytes()
    found = lab.run(_BAD)
    assert found["qc_passed"] is False and found["qc_regen_hold"] is True
    lab.run(_OK)
    assert lab.generated == 0 and lab.image().read_bytes() == before
    fixed = lab.run(_OK, overwrite=True)
    assert lab.generated == 1 and fixed["qc_passed"] is True and "qc_regen_hold" not in fixed


@pytest.mark.parametrize("kw", [{"auto_qc": False}, {"mock": True}, {"dry_run": True}])
def test_no_recheck_when_qc_is_not_applicable(lab, kw):
    lab.run(_BYPASS)
    item = lab.run(_OK, **kw)
    assert lab.checked == 0 and item["qc_passed"] is None


def test_summary_reports_recheck(tmp_path, capsys):
    target = GenerationTarget(code="001", section="emotions", label="미소", assembled_prompt="", is_nude=False, output_filename="a.webp")
    res = GenerationResult(target=target, success=True, qc_passed=False, qc_reason="손 증식", skipped=True, qc_rechecked=True)
    print_batch_summary("t", [res], tmp_path, 1.0)
    print_overall_batch_summary([res], 1.0)
    out = capsys.readouterr().out
    assert "재검사: 1개 (합격 0개, 불량 1개)" in out and "기존 이미지 재검사에서 확인" in out
    assert "한도 초과" not in out and "전수 정상 합격" not in out and "100% 정상" not in out
