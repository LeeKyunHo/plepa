"""scripts/review_sheet.py: 판정용 시트."""

import json
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import review_sheet as rs  # noqa: E402


def _folder(tmp_path, count):
    for i in range(count):
        Image.new("RGB", (208, 304), (40 * i % 255, 90, 120)).save(tmp_path / f"a_{i:02d}.png")
    return tmp_path


def _found(*boxes):
    return lambda img: [(b, "x", 0.9) for b in boxes]


def test_sheets_cover_every_image_and_list_seeds(tmp_path):
    folder = _folder(tmp_path, 5)
    items = [{"output_filename": "a_00.png", "seed": 77}, {"output_filename": None}]
    (folder / "_batch_manifest.json").write_text(json.dumps({"items": items}), encoding="utf-8")
    images = rs.find_images(folder)
    made = rs.build_sheets(folder, images, 0, _found((10, 10, 60, 60)), _found())
    assert [m.name for m in made] == ["sheet_001.jpg", "sheet_002.jpg"]
    index = (folder / rs.SHEET_DIR / "index.md").read_text(encoding="utf-8")
    assert all(p.name in index for p in images)
    assert "| 77 | 1 | 0 |" in index
    assert rs.find_images(folder) == images, "만든 시트를 다시 묶으면 안 됩니다"


def test_skip_continues_numbering_without_overwriting(tmp_path):
    folder = _folder(tmp_path, 6)
    images = rs.find_images(folder)
    rs.build_sheets(folder, images[:4], 0, _found(), _found())
    made = rs.build_sheets(folder, images[4:], 4, _found(), _found())
    assert made[0].name == "sheet_002.jpg"
    assert {p.name for p in (folder / rs.SHEET_DIR).glob("*.md")} == {"index.md", "index_005.md"}


@pytest.mark.parametrize("box", [(0, 0, 20, 20), (190, 290, 208, 304), (0, 0, 208, 304)])
def test_crop_stays_inside_image(box):
    crop = rs.crop_square(Image.new("RGB", (208, 304)), box, 0.4)
    assert abs(crop.width - crop.height) <= 1 and crop.width <= 208


def test_low_scores_are_dropped_and_boxes_read_left_to_right():
    found = [((50, 0, 60, 10), "x", 0.9), ((0, 0, 10, 10), "x", 0.8), ((20, 0, 30, 10), "x", 0.1)]
    assert [b[0] for b in rs._best(found, 0.35, 3)] == [0, 50]


def test_rejects_skip_that_breaks_sheet_numbers(tmp_path):
    with pytest.raises(SystemExit):
        rs.main([str(tmp_path), "--skip", "3"])
