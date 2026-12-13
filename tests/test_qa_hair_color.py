"""머리 크롭 다인 장면의 머리색 QC(qa_hair_color) 테스트."""

from types import SimpleNamespace

import numpy as np
import pytest
from PIL import Image, ImageDraw

from plepa_engine import qa_validator
from plepa_engine.qa_hair_color import (
    _srgb_to_lab,
    check_hair_colors,
    classify_crown,
    expected_hair_classes,
    hair_class_from_desc,
)
from plepa_engine.services.generation.prepare import _multi_char_hair_descs
from plepa_engine.services.generation.qc_runner import _run_qc_checks_for_attempt

SILVER = "sleek platinum silver short bob hair with straight bangs, deep violet eyes"
BLACK = "long straight black hair with bangs, navy blue hair ribbon, dark blue eyes"


@pytest.mark.parametrize(
    "desc, expected",
    [
        (SILVER, "light"),
        (BLACK, "dark"),
        ("white hair, red eyes", "light"),
        ("golden blonde twin tails hair", None),
        ("dark brown wavy hair", None),
        ("black and white hair", None),
        ("blue eyes, freckles", None),
        ("", None),
    ],
)
def test_hair_class_from_desc(desc, expected):
    assert hair_class_from_desc(desc) == expected


def test_expected_classes_skip_when_any_ambiguous():
    assert expected_hair_classes([SILVER, BLACK]) == ("light", "dark")
    assert expected_hair_classes([SILVER, "brown hair"]) is None
    assert expected_hair_classes([]) is None


def test_srgb_to_lab_reference_values():
    lab = _srgb_to_lab(np.array([[255, 255, 255], [0, 0, 0], [255, 0, 0]], dtype=np.uint8))
    assert lab[0] == pytest.approx([100.0, 0.0, 0.0], abs=0.1)
    assert lab[1] == pytest.approx([0.0, 0.0, 0.0], abs=0.1)
    assert lab[2] == pytest.approx([53.24, 80.09, 67.20], abs=0.1)


@pytest.mark.parametrize(
    "col, expected",
    [
        ({"p25": 34.5, "chroma": 5.0, "hue": 280.0}, "dark"),  # 밝은 조명에서 남색으로 뜬 흑발
        ({"p25": 45.5, "chroma": 8.0, "hue": 90.0}, "light"),  # 그늘진 은발
        ({"p25": 60.0, "chroma": 25.0, "hue": 62.0}, "light"),  # 햇빛에 노랗게 뜬 은발
        ({"p25": 60.0, "chroma": 25.0, "hue": 33.0}, "offhue"),  # 분홍·주황
        ({"p25": 60.0, "chroma": 15.0, "hue": 33.0}, "light"),  # 채도 낮으면 색상각 무시
    ],
)
def test_classify_crown(col, expected):
    assert classify_crown(col) == expected


H = 832
_HEAD_L, _HEAD_R = (200, 100, 500, 450), (700, 100, 1000, 450)
_SILVER_RGB, _BLACK_RGB, _PINK_RGB = (205, 205, 215), (25, 25, 35), (235, 150, 185)


def _image(left_rgb, right_rgb):
    im = Image.new("RGB", (1216, H), (120, 160, 120))
    draw = ImageDraw.Draw(im)
    draw.rectangle(_HEAD_L, fill=left_rgb)
    draw.rectangle(_HEAD_R, fill=right_rgb)
    return im


def test_check_hair_colors_on_synthetic_heads():
    exp = ("light", "dark")
    assert check_hair_colors(_image(_SILVER_RGB, _BLACK_RGB), [_HEAD_L, _HEAD_R], [], exp) == (["light", "dark"], None)
    classes, err = check_hair_colors(_image(_BLACK_RGB, _BLACK_RGB), [_HEAD_L, _HEAD_R], [], exp)
    assert classes == ["dark", "dark"] and "어두운 머리: 2개 > 1개" in err
    classes, err = check_hair_colors(_image(_SILVER_RGB, _SILVER_RGB), [_HEAD_L, _HEAD_R], [], exp)
    assert "밝은 머리: 2개 > 1개" in err
    classes, err = check_hair_colors(_image(_PINK_RGB, _BLACK_RGB), [_HEAD_L, _HEAD_R], [], exp)
    assert classes[0] == "offhue" and "이탈" in err


def test_face_box_is_masked_out_of_crown():
    # 정수리 띠 전체를 얼굴 박스가 덮으면 측정 픽셀이 없어 그 머리는 판정하지 않습니다.
    classes, err = check_hair_colors(_image(_BLACK_RGB, _BLACK_RGB), [_HEAD_L, _HEAD_R], [_HEAD_R], ("light", "dark"))
    assert classes == ["dark"] and err is None


def _patch(monkeypatch, heads):
    monkeypatch.setattr(qa_validator, "HAS_IMGUTILS", True)
    monkeypatch.setattr(qa_validator, "check_blur_aesthetic_and_burn", lambda **kwargs: None)
    monkeypatch.setattr(qa_validator, "detect_person", lambda _im: [((10, 10, 200, 350), "person", 0.9)] * 3)
    monkeypatch.setattr(qa_validator, "detect_heads", lambda _im: [(b, "head", 0.9) for b in heads])
    faces = [((b[0] + 40, b[1] + 160, b[2] - 40, b[3]), "face", 0.9) for b in heads]
    monkeypatch.setattr(qa_validator, "detect_faces", lambda _im: faces)
    monkeypatch.setattr(qa_validator, "detect_hands", lambda _im: [((80, 150, 120, 190), "hand", 0.9)] * 4)


_KW = dict(
    is_solo_scene=False, is_two_person=True, is_offscreen_partner=True, expected_girls=2,
    allow_partner_head=True, allow_partner_shadow_face=True, check_color_burn=False,
)
_CROP = "2girls, 1boy, male head out of frame"


def test_validator_rejects_hair_bleed_only_with_descs_and_crop_prompt(monkeypatch):
    _patch(monkeypatch, [_HEAD_L, _HEAD_R])
    img = _image(_BLACK_RGB, _BLACK_RGB)
    ok, reason, metrics = qa_validator.validate_generated_image(img, prompt=_CROP, char_hair_descs=(SILVER, BLACK), **_KW)
    assert not ok and "머리색 불일치" in reason and metrics["hair_classes"] == ["dark", "dark"]
    assert qa_validator.validate_generated_image(img, prompt=_CROP, **_KW)[0], "설명 없으면 검사 안 함"
    assert qa_validator.validate_generated_image(img, prompt="2girls, 1boy, sofa", char_hair_descs=(SILVER, BLACK), **_KW)[0]
    assert qa_validator.validate_generated_image(img, prompt=_CROP, char_hair_descs=(SILVER, "brown hair"), **_KW)[0]


def test_validator_accepts_matching_hair(monkeypatch):
    _patch(monkeypatch, [_HEAD_L, _HEAD_R])
    ok, reason, metrics = qa_validator.validate_generated_image(
        _image(_BLACK_RGB, _SILVER_RGB), prompt=_CROP, char_hair_descs=(SILVER, BLACK), **_KW
    )
    assert ok, reason
    assert sorted(metrics["hair_classes"]) == ["dark", "light"]


def test_hair_measure_error_does_not_bypass_other_checks(monkeypatch):
    _patch(monkeypatch, [_HEAD_L, _HEAD_R])
    import plepa_engine.qa_multi_rules as rules

    def _boom(*_a, **_k):
        raise ValueError("측정 실패")

    monkeypatch.setattr(rules, "check_hair_colors", _boom)
    ok, reason, metrics = qa_validator.validate_generated_image(
        _image(_BLACK_RGB, _BLACK_RGB), prompt=_CROP, char_hair_descs=(SILVER, BLACK), **_KW
    )
    assert ok, reason
    assert "qc_bypassed" not in metrics and metrics["hair_check_skipped"] == "측정 실패"


def test_prepare_collects_hair_descs_only_for_pairs():
    char = SimpleNamespace(appearance=SimpleNamespace(face_and_hair=SILVER))
    co = SimpleNamespace(appearance=SimpleNamespace(face_and_hair=BLACK))
    assert _multi_char_hair_descs(char, SimpleNamespace(co_char=co), 2) == (SILVER, BLACK)
    assert _multi_char_hair_descs(char, SimpleNamespace(co_char=co), 1) == ()
    assert _multi_char_hair_descs(char, SimpleNamespace(co_char=None), 2) == ()


def test_qc_runner_passes_hair_descs_to_validator(tmp_path):
    seen = {}

    def _validate(**kwargs):
        seen.update(kwargs)
        return True, "", {}

    pose = SimpleNamespace(
        mob_tier=None, prompt="", partner_pos="", mob_shadow=False, label="t",
        is_solo_scene=False, is_two_person=True, is_offscreen_partner=True,
    )
    target = SimpleNamespace(assembled_prompt=_CROP, code="900", section="multi")
    item = SimpleNamespace(
        code="900", pose=pose, out_path=tmp_path / "x.png", target=target, is_nude=False,
        expected_girls=2, char_hair_descs=(SILVER, BLACK),
    )
    _run_qc_checks_for_attempt(
        item=item, char=SimpleNamespace(gender="female"), attempt=0,
        params=SimpleNamespace(prompt_alert_threshold=99, max_retries=0), validate_fn=_validate, quiet=True,
    )
    assert seen["char_hair_descs"] == (SILVER, BLACK) and seen["prompt"] == _CROP
