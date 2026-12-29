"""소품과 시키지 않은 것 경고. 숫자는 실제로 눈으로 불량·정상을 가른 그림에서 읽은 값입니다."""

import pytest

from plepa_engine.qa_tags import compare_tags, redo_warnings


@pytest.mark.parametrize("prompt,tags,expected", [
    ("sitting on a sofa, holding a cushion in front of own chest", {"pillow": 0.61, "holding_pillow": 0.05, "holding": 0.26, "sitting": 0.93}, "소품: 쿠션·베개을(를) 들고 있지 않음"),
    ("standing, holding an umbrella", {"standing": 0.9}, "소품: 우산 안 보임"),
    ("leaning on a railing", {"railing": 0.64, "ass": 0.95}, "예상 밖: 뒤태가 강조됨"),
    ("standing, one hand on the sword hilt", {"sword": 0.98, "holding_sword": 0.63, "katana": 0.68}, "예상 밖: 일본도로 보임"),
    ("from behind, facing away, walking away, full body", {"full_body": 0.8, "looking_at_viewer": 0.7}, "구도: 뒤돌아보는 모습이 아님"),
    ("kneeling on the ground, sitting on own heels", {"kneeling": 0.52, "sitting": 0.6, "high_heels": 0.84}, "예상 밖: 하이힐을 신음"),
])
def test_defects_found_by_eye_are_reported(prompt, tags, expected):
    warnings = compare_tags(tags, prompt)
    assert expected in warnings and expected in redo_warnings(warnings)


@pytest.mark.parametrize("prompt,tags", [
    ("sitting on a sofa, holding a cushion", {"pillow": 0.7, "holding_pillow": 0.20, "sitting": 0.9}),
    ("standing, holding a paper lantern, looking back at viewer", {"lantern": 0.95, "holding_lantern": 0.54, "looking_back": 0.8, "standing": 0.6, "ass": 0.32}),
    ("standing, black high heels", {"standing": 0.9, "high_heels": 0.9}),
    ("standing, from behind", {"standing": 0.9, "from_behind": 0.9, "ass": 0.9}),
    ("standing, night street, paper lantern", {"standing": 0.9}),
])
def test_requested_or_correct_images_are_quiet(prompt, tags):
    assert not redo_warnings(compare_tags(tags, prompt))


def test_two_person_and_garment_free_scenes_are_skipped():
    tags = {"ass": 0.95, "standing": 0.9}
    assert not redo_warnings(compare_tags(tags, "standing", two_person=True))
    assert not redo_warnings(compare_tags(tags, "standing", skip_garments=True))
