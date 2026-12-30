"""다인 포즈에 쓰는 캐릭터 외형 문구와 다인 자동 검사 확인."""

from PIL import Image

from plepa_engine import qa_validator
from plepa_engine.multi_character import extract_character_traits
from plepa_engine.services.character_service import default_character_service


def _load_aya_yur():
    aya = next(c for c, _ in default_character_service.resolve_characters("aya", roster="campus"))
    yur = next(c for c, _ in default_character_service.resolve_characters("yur", roster="campus"))
    return aya, yur


def test_extract_character_traits_strips_solo_and_fixed_expression():
    aya, _ = _load_aya_yur()
    clothed_traits = extract_character_traits(aya, nude=False).lower()
    assert "1girl" not in clothed_traits
    assert "solo" not in clothed_traits
    assert "cool calm expression" not in clothed_traits
    assert "white dress shirt" in clothed_traits


def test_qa_validator_expected_girls_2_yuri_and_3p(monkeypatch, tmp_path):
    img_path = tmp_path / "sample.png"
    Image.new("RGB", (512, 384), (210, 195, 190)).save(img_path)
    monkeypatch.setattr(qa_validator, "HAS_IMGUTILS", True)
    monkeypatch.setattr(qa_validator, "check_blur_aesthetic_and_burn", lambda **kwargs: None)

    def _mock_counts(persons=2, heads=2, faces=2, hands=4):
        monkeypatch.setattr(qa_validator, "detect_person", lambda _im: [((10, 10, 200, 350), "person", 0.9)] * persons)
        monkeypatch.setattr(qa_validator, "detect_heads", lambda _im: [((40, 20, 120, 110), "head", 0.9)] * heads)
        monkeypatch.setattr(qa_validator, "detect_faces", lambda _im: [((50, 30, 110, 100), "face", 0.9)] * faces)
        monkeypatch.setattr(qa_validator, "detect_hands", lambda _im: [((80, 150, 120, 190), "hand", 0.9)] * hands)

    # 1) 백합 2인 정상 통과
    _mock_counts(persons=2, heads=2, faces=2, hands=4)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=False, expected_girls=2,
        prompt="2girls, yuri, upper body", check_color_burn=False,
    )
    assert ok, reason

    # 2) 백합에서 1명으로 붕괴 시 탈락
    _mock_counts(persons=1, heads=1, faces=1, hands=2)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=False, expected_girls=2,
        prompt="2girls, yuri, upper body", check_color_burn=False,
    )
    assert not ok and "인원 부족" in reason

    # 3) 3P(여캐2 + 남캐1): 3명·손 6개 허용, 7개 차단
    _mock_counts(persons=3, heads=2, faces=2, hands=6)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=True, is_offscreen_partner=True,
        expected_girls=2, prompt="2girls, 1boy, head out of frame", check_color_burn=False,
    )
    assert ok, reason

    _mock_counts(persons=3, heads=2, faces=2, hands=7)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=True, is_offscreen_partner=True,
        expected_girls=2, prompt="2girls, 1boy, head out of frame", check_color_burn=False,
    )
    assert not ok and "손 증식" in reason

    # 4) 3P에서 남캐 head out of frame이 있어도 여캐 1명 붕괴(persons=1, faces=1)는 반드시 탈락
    _mock_counts(persons=1, heads=1, faces=1, hands=1)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=True, is_offscreen_partner=True,
        expected_girls=2, prompt="2girls, 1boy, male head out of frame, partner head out of frame", check_color_burn=False,
    )
    assert not ok and "인원 부족" in reason
