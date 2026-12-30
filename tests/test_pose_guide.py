"""scripts/pose_guide.py: 관절 설계로 만드는 다인 포즈 가이드."""

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import pose_guide as pg  # noqa: E402


def _person(cx, z=170, **extra):
    joints = {
        "nose": [cx, 60, z], "neck": [cx, 82, z], "rsho": [cx - 18, 90, z], "lsho": [cx + 18, 90, z],
        "rwri": [cx - 26, 160, z], "relb": [cx - 24, 125, z], "lwri": [cx + 26, 160, z], "lelb": [cx + 24, 125, z],
        "rhip": [cx - 10, 160, z], "lhip": [cx + 10, 160, z], "rknee": [cx - 11, 220, z], "lknee": [cx + 11, 220, z],
        "rank": [cx - 11, 280, z], "lank": [cx + 11, 280, z],
    }
    return {"unit": 22, "joints": joints, **extra}


def _spec(*people, **extra):
    return {"size": [208, 304], "background": 40, "people": list(people), **extra}


def _top(mask):
    return int(np.where(np.asarray(mask) > 0)[0].min())


def test_nearer_person_covers_the_other_and_areas_never_overlap():
    depth, (back, front) = pg.render_sketch(_spec(_person(100, z=120), _person(112, z=200)))
    back, front = np.asarray(back) > 0, np.asarray(front) > 0
    assert not (back & front).any() and front.sum() > back.sum() > 0
    assert np.asarray(depth)[130, 112] > np.asarray(depth)[130, 5]


def test_height_changes_only_that_person_and_keeps_feet_and_joined_hands():
    spec = _spec(_person(60), _person(140, height=0.8), touch=[[0, "lwri", 1, "rwri"]])
    moved = pg.apply_heights(spec)["people"]
    assert moved[1]["joints"]["rank"][1] == 280 and moved[0]["joints"]["nose"] == [60, 60, 170]
    assert moved[0]["joints"]["lwri"] == moved[1]["joints"]["rwri"]
    tall, short = pg.render_sketch(spec)[1]
    assert _top(short) - _top(tall) > 30


def test_view_zooms_in_and_leaves_feet_outside():
    wide = _spec(_person(100))
    near = {**wide, "view": [35, 30, 130]}
    assert pg.apply_view(near)["people"][0]["joints"]["rank"][1] > 304
    assert (np.asarray(pg.render_sketch(near)[1][0]) > 0).sum() > (np.asarray(pg.render_sketch(wide)[1][0]) > 0).sum() * 1.3


def test_side_facing_bulges_toward_the_front_of_the_body():
    """옆모습의 앞뒤가 없어 뒤에서 안는 자세가 마주 안기로 나오던 문제(2026-12-30)."""
    def edges(facing):
        person = _person(100, facing=facing)
        person["joints"] = {k: [100 + (x - 100) * 0.2, y, z] for k, (x, y, z) in person["joints"].items()}
        area = np.asarray(pg.render_sketch(_spec(person))[1][0])[100:118]
        columns = np.where(area > 0)[1]
        return columns.min(), columns.max()

    left, right = edges("left"), edges("right")
    assert left[0] < right[0] and left[1] < right[1]


def test_sketch_command_writes_depth_masks_and_check_sheet(tmp_path):
    spec = tmp_path / "spec.json"
    spec.write_text(json.dumps(_spec(_person(60), _person(140))), encoding="utf-8")
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "pose_guide.py"), "sketch", str(spec), str(tmp_path / "out")], capture_output=True)
    assert done.returncode == 0, done.stderr
    assert {p.name for p in (tmp_path / "out").iterdir()} == {"depth.png", "mask_A.png", "mask_B.png", "check.png"}
    assert Image.open(tmp_path / "out" / "depth.png").size == (208, 304)


@pytest.mark.parametrize("path", sorted((ROOT / "data" / "anima_poses" / "sketches").glob("*.json")), ids=lambda p: p.stem)
def test_saved_sketches_show_every_person(path):
    spec = json.loads(path.read_text(encoding="utf-8"))
    masks = pg.render_sketch(spec)[1]
    assert len(masks) == len(spec["people"]) and all((np.asarray(m) > 0).mean() > 0.03 for m in masks)
