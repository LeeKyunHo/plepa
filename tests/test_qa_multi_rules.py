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


# ── 잘린 머리(위 가장자리 얇은 박스) 허용 ──────────────────────────────
from plepa_engine.qa_multi_rules import drop_excess_top_slivers, is_cropped_top_sliver  # noqa: E402

H = 832


def _det(y0, y1, conf=0.9, x0=100):
    return ((x0, y0, x0 + 200, y1), "head", conf)


@pytest.mark.parametrize(
    "box, expected",
    [
        ((0, 0, 100, 138), True),     # 턱만 보이는 잘린 머리 (높이 17%)
        ((0, 9, 100, 160), True),     # 가장자리 2% 이내 시작
        ((0, 0, 100, 319), False),    # 가장자리에 붙었지만 큰 머리 (추가 인물)
        ((0, 9, 100, 235), False),    # 기생 머리 (높이 27%)
        ((0, 44, 100, 357), False),   # 가장자리에서 떨어진 머리
    ],
)
def test_is_cropped_top_sliver(box, expected):
    assert is_cropped_top_sliver(box, H) is expected


def test_drop_only_excess_slivers():
    girls = [_det(60, 380), _det(50, 400, x0=700)]
    chin = _det(0, 120, x0=450)
    kept, dropped = drop_excess_top_slivers(girls + [chin], H, 2, 0.55)
    assert dropped == 1 and chin not in kept and len(kept) == 2
    kept, dropped = drop_excess_top_slivers(girls[:1] + [chin], H, 2, 0.55)
    assert dropped == 0 and len(kept) == 2, "초과가 없으면 얇은 박스도 그대로 셈"
    low_conf_chin = _det(0, 120, conf=0.4)
    kept, dropped = drop_excess_top_slivers(girls + [low_conf_chin], H, 2, 0.55)
    assert dropped == 0 and low_conf_chin in kept, "어차피 세지 않는 저신뢰 박스는 건드리지 않음"
    extra = _det(80, 400, x0=900)
    kept, dropped = drop_excess_top_slivers(girls + [extra, chin], H, 2, 0.55)
    assert dropped == 1 and extra in kept, "추가 인물 머리는 남아서 불량으로 잡힘"


def _patch_detectors(monkeypatch, heads, faces):
    monkeypatch.setattr(qa_validator, "HAS_IMGUTILS", True)
    monkeypatch.setattr(qa_validator, "check_blur_aesthetic_and_burn", lambda **kwargs: None)
    monkeypatch.setattr(qa_validator, "detect_person", lambda _im: [((10, 10, 200, 350), "person", 0.9)] * 3)
    monkeypatch.setattr(qa_validator, "detect_heads", lambda _im: list(heads))
    monkeypatch.setattr(qa_validator, "detect_faces", lambda _im: list(faces))
    monkeypatch.setattr(qa_validator, "detect_hands", lambda _im: [((80, 150, 120, 190), "hand", 0.9)] * 4)


_KW = dict(
    is_solo_scene=False, is_two_person=True, is_offscreen_partner=True, expected_girls=2,
    allow_partner_head=True, allow_partner_shadow_face=True, check_color_burn=False,
)


def test_validator_accepts_cropped_chin_in_head_crop_scene(monkeypatch, tmp_path):
    img_path = tmp_path / "c.png"
    Image.new("RGB", (1216, H), (200, 200, 200)).save(img_path)
    heads = [_det(44, 357, x0=728), _det(61, 376, x0=229), _det(0, 138, x0=482)]
    faces = [((295, 191, 478, 376), "face", 0.87), ((762, 178, 939, 361), "face", 0.87), ((518, 0, 727, 150), "face", 0.86)]
    _patch_detectors(monkeypatch, heads, faces)
    ok, reason, metrics = qa_validator.validate_generated_image(img_path, prompt="2girls, 1boy, male head out of frame", **_KW)
    assert ok, reason
    assert metrics["heads"] == 2 and metrics["faces"] == 2
    assert metrics["cropped_top_heads"] == 1 and metrics["cropped_top_faces"] == 1


def test_validator_still_rejects_tall_extra_head_at_top(monkeypatch, tmp_path):
    img_path = tmp_path / "x.png"
    Image.new("RGB", (1216, H), (200, 200, 200)).save(img_path)
    heads = [_det(45, 360, x0=727), _det(123, 332, x0=390), _det(0, 319, x0=451)]
    faces = [((496, 114, 700, 327), "face", 0.87), ((752, 177, 935, 366), "face", 0.87), ((408, 187, 543, 333), "face", 0.85)]
    _patch_detectors(monkeypatch, heads, faces)
    ok, reason, _ = qa_validator.validate_generated_image(img_path, prompt="2girls, 1boy, male head out of frame", **_KW)
    assert not ok and "화면 밖" in reason


def test_slivers_counted_when_no_crop_instruction(monkeypatch, tmp_path):
    img_path = tmp_path / "n.png"
    Image.new("RGB", (1216, H), (200, 200, 200)).save(img_path)
    heads = [_det(44, 357, x0=728), _det(61, 376, x0=229), _det(0, 138, x0=482)]
    _patch_detectors(monkeypatch, heads, [])
    _ok, _reason, metrics = qa_validator.validate_generated_image(img_path, prompt="2girls, 1boy, sofa", **_KW)
    assert metrics["heads"] == 3 and "cropped_top_heads" not in metrics


# ── 캐릭터 축소(머리 크기 불균형) ─────────────────────────────────────
from plepa_engine.qa_multi_rules import HEAD_SIZE_MIN_RATIO, head_size_ratio  # noqa: E402


def test_head_size_ratio_excludes_top_edge_and_low_conf():
    assert head_size_ratio([_det(50, 448), _det(118, 312)], H, 0.55) == pytest.approx(194 / 398, abs=1e-3)
    assert head_size_ratio([_det(88, 305), _det(0, 89)], H, 0.55) is None, "위 가장자리에 걸친 잘린 여캐 머리는 비교 제외"
    assert head_size_ratio([_det(50, 448), _det(118, 200, conf=0.4)], H, 0.55) is None, "저신뢰 박스는 비교 제외"
    assert head_size_ratio([_det(50, 448)], H, 0.55) is None


def test_rule_rejects_shrunken_character_only_below_threshold():
    p = "2girls, 1boy, male head out of frame"
    assert "크기 불균형" in check_offscreen_head_scene(p, {"heads": 2, "faces": 2, "head_size_ratio": 0.49}, 2)
    assert check_offscreen_head_scene(p, {"heads": 2, "faces": 2, "head_size_ratio": HEAD_SIZE_MIN_RATIO}, 2) is None
    assert check_offscreen_head_scene(p, {"heads": 2, "faces": 2, "head_size_ratio": None}, 2) is None
    assert check_offscreen_head_scene("2girls, 1boy", {"heads": 2, "faces": 2, "head_size_ratio": 0.3}, 2) is None


def test_validator_rejects_shrunken_character(monkeypatch, tmp_path):
    img_path = tmp_path / "s2.png"
    Image.new("RGB", (1216, H), (200, 200, 200)).save(img_path)
    heads = [_det(50, 448, x0=327), _det(118, 312, x0=900), _det(0, 120, x0=416)]
    faces = [((412, 219, 651, 450), "face", 0.86), ((944, 188, 1064, 313), "face", 0.86), ((482, 0, 779, 134), "face", 0.82)]
    _patch_detectors(monkeypatch, heads, faces)
    ok, reason, metrics = qa_validator.validate_generated_image(img_path, prompt="2girls, 1boy, male head out of frame", **_KW)
    assert not ok and "크기 불균형" in reason
    assert metrics["head_size_ratio"] < HEAD_SIZE_MIN_RATIO
