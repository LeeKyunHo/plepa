"""머리 크롭 지시가 있는 다인 장면의 Auto-QC 머리·얼굴 수 규칙 테스트."""

import pytest
from PIL import Image

from plepa_engine import qa_validator
from plepa_engine.qa_multi_rules import check_offscreen_head_scene, prompt_crops_partner_head


@pytest.mark.parametrize(
    "prompt, expected",
    [
        ("2girls, 1boy, (male head out of frame:1.2)", True),
        ("male friend sitting in center with head cropped above top edge", True),
        ("partner face out of view", True),
        ("2girls, 1boy, looking at viewer", False),
        ("2girls, out of frame lighting", False),
    ],
)
def test_prompt_detection(prompt, expected):
    assert prompt_crops_partner_head(prompt) is expected


def test_rule_scope_and_limits():
    p = "2girls, 1boy, male head out of frame"
    assert check_offscreen_head_scene(p, {"heads": 2, "faces": 2}, 2) is None
    assert "머리" in check_offscreen_head_scene(p, {"heads": 3, "faces": 2}, 2)
    assert "얼굴" in check_offscreen_head_scene(p, {"heads": 2, "faces": 3}, 2)
    assert check_offscreen_head_scene("2girls, 1boy", {"heads": 3, "faces": 3}, 2) is None, "크롭 지시 없으면 기존 규칙만"
    assert check_offscreen_head_scene(p, {"heads": 3, "faces": 3}, 1) is None, "1인 씬은 대상 아님"


def test_validator_rejects_extra_head_even_when_partner_head_allowed(monkeypatch, tmp_path):
    img_path = tmp_path / "s.png"
    Image.new("RGB", (512, 384), (200, 200, 200)).save(img_path)
    monkeypatch.setattr(qa_validator, "HAS_IMGUTILS", True)
    monkeypatch.setattr(qa_validator, "check_blur_aesthetic_and_burn", lambda **kwargs: None)
    monkeypatch.setattr(qa_validator, "detect_person", lambda _im: [((10, 10, 200, 350), "person", 0.9)] * 3)
    monkeypatch.setattr(qa_validator, "detect_heads", lambda _im: [((40, 20, 120, 110), "head", 0.9)] * 3)
    monkeypatch.setattr(qa_validator, "detect_faces", lambda _im: [((50, 30, 110, 100), "face", 0.9)] * 3)
    monkeypatch.setattr(qa_validator, "detect_hands", lambda _im: [((80, 150, 120, 190), "hand", 0.9)] * 4)
    kwargs = dict(
        is_solo_scene=False, is_two_person=True, is_offscreen_partner=True, expected_girls=2,
        allow_partner_head=True, allow_partner_shadow_face=True, check_color_burn=False,
    )
    ok, reason, _ = qa_validator.validate_generated_image(img_path, prompt="2girls, 1boy, sofa", **kwargs)
    assert ok, reason
    ok, reason, _ = qa_validator.validate_generated_image(img_path, prompt="2girls, 1boy, male head out of frame", **kwargs)
    assert not ok and "화면 밖" in reason
