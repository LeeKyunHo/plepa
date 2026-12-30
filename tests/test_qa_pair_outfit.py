"""애니마 2인 포즈의 사람별 옷 검사."""

import pytest
from PIL import Image, ImageDraw

from plepa_engine import qa_pair_outfit as qa
from plepa_engine.qa_tags import redo_warnings

KNIT = "1girl, dark blue hair, black turtleneck sweater, long grey skirt"
DRESS = "1girl, jet-black hair, light pink short-sleeved scoop neck mini dress"


@pytest.mark.parametrize("tags, look, expected", [
    ({"red_sweater": 0.87, "black_sweater": 0.35, "skirt": 0.9}, KNIT, "니트 색이 검은색이 아니라 빨간색"),
    ({"skirt": 0.02, "pants": 0.9}, KNIT, "치마가 안 보이거나"),
    ({"skirt": 0.9, "cardigan": 0.51}, KNIT, "없던 가디건"),
    ({"skirt": 0.9, "red_hair": 0.55, "brown_hair": 0.4}, KNIT, "머리 색이 빨간색"),
    ({"long_sleeves": 0.8}, DRESS, "반소매가 긴소매"),
    ({"short_sleeves": 0.9, "turtleneck": 0.76}, DRESS, "트인 목선"),
    ({"short_sleeves": 0.8, "long_dress": 0.32}, DRESS, "짧은 원피스"),
])
def test_known_outfit_failures_are_found(tags, look, expected):
    assert any(expected in change for change in qa.outfit_changes(tags, look))


@pytest.mark.parametrize("tags, look", [
    # 옆 사람의 검은 셔츠가 조금 걸치거나 조명 때문에 머리가 갈색으로 읽힌 정상 그림
    ({"pink_dress": 0.77, "black_shirt": 0.85, "short_sleeves": 0.78, "brown_hair": 0.9}, DRESS),
    ({"short_sleeves": 0.74, "long_sleeves": 0.49, "pink_dress": 0.9}, DRESS),
    ({"black_sweater": 0.5, "blue_sweater": 0.28, "skirt": 0.9, "turtleneck": 0.8, "pants": 0.8}, KNIT),
])
def test_normal_images_stay_quiet(tags, look):
    assert qa.outfit_changes(tags, look) == []


def test_only_women_are_cropped_and_colors_trigger_a_redraw(tmp_path, monkeypatch):
    image, mask = tmp_path / "a.png", tmp_path / "m.png"
    Image.new("RGB", (100, 80)).save(image)
    area = Image.new("L", (100, 80))
    ImageDraw.Draw(area).rectangle((50, 10, 89, 69), fill=255)
    area.save(mask)
    sizes = []
    monkeypatch.setattr(qa, "read_tags", lambda crop: sizes.append(crop.size) or {"red_sweater": 0.9, "skirt": 0.9})
    warnings = qa.pair_outfit_warnings(image, [("1boy, male, black sweater", mask), (KNIT, mask)])
    assert sizes == [(40, 60)]
    assert warnings == ["의상: 2번째 사람의 니트 색이 검은색이 아니라 빨간색으로 보임"] == redo_warnings(warnings)


def test_failure_to_read_does_not_stop_generation(tmp_path):
    assert qa.pair_outfit_warnings(tmp_path / "none.png", [(KNIT, tmp_path / "none.png")]) == []
