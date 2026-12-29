"""눈물점 후처리: 자리 계산, 건너뛰는 조건, 원본 보존."""
import math
from types import SimpleNamespace

import pytest
from PIL import Image

from plepa_engine import face_mole
from plepa_engine.models import CharacterConfig

EYES = [(100, 100, 150, 130), (200, 100, 250, 130)]


def test_position_is_below_outer_side_of_chosen_eye():
    x, y = face_mole.mole_position(EYES, "right")
    assert 100 < x < 125 and y > 130
    x2, y2 = face_mole.mole_position(EYES, "left")
    assert 225 < x2 < 250 and y2 == pytest.approx(y)


def test_position_follows_head_tilt():
    tilted = [(100, 100, 150, 130), (200, 130, 250, 160)]
    x, y = face_mole.mole_position(tilted, "right")
    base = face_mole.mole_position(EYES, "right")
    c = (125, 115)
    assert math.dist((x, y), c) == pytest.approx(math.dist(base, c))
    assert x < base[0]


@pytest.mark.parametrize("eyes", [
    EYES[:1], [(100, 100, 150, 130), (200, 100, 215, 130)], [(100, 100, 150, 130), (130, 300, 180, 330)],
])
def test_unclear_eyes_are_skipped(eyes):
    assert face_mole.mole_position(eyes, "right") is None


def _save(tmp_path):
    p = tmp_path / "a.webp"
    Image.new("RGB", (400, 400), (250, 220, 205)).save(p, "WEBP", quality=95)
    return p


def _item(path, solo=True):
    return SimpleNamespace(out_path=path, expected_girls=1, pose=SimpleNamespace(is_two_person=not solo))


def _patch(monkeypatch, faces=1):
    import imgutils.detect as det
    monkeypatch.setattr(det, "detect_faces", lambda img: [((80, 40, 270, 260), "face", 0.9)] * faces)
    monkeypatch.setattr(det, "detect_eyes", lambda img: [(b, "eye", 0.9) for b in EYES])


def test_apply_draws_one_mole_and_keeps_format(tmp_path, monkeypatch):
    _patch(monkeypatch)
    p = _save(tmp_path)
    assert face_mole.apply_face_mole(_item(p), SimpleNamespace(face_mole="right"))
    with Image.open(p) as im:
        assert im.format == "WEBP" and im.size == (400, 400)
        x, y = face_mole.mole_position(EYES, "right")
        assert sum(im.convert("RGB").getpixel((round(x), round(y)))) < 450
    assert [f.name for f in tmp_path.iterdir()] == ["a.webp"]


@pytest.mark.parametrize("mole,solo,faces", [("", True, 1), ("up", True, 1), ("right", False, 1), ("right", True, 2)])
def test_apply_leaves_file_untouched(tmp_path, monkeypatch, mole, solo, faces):
    _patch(monkeypatch, faces)
    p = _save(tmp_path)
    before = p.read_bytes()
    assert not face_mole.apply_face_mole(_item(p, solo), SimpleNamespace(face_mole=mole))
    assert p.read_bytes() == before


def test_hair_colored_spot_is_not_skin():
    face = (80, 40, 270, 260)
    for hair in ((40, 50, 90), (200, 185, 225)):
        img = Image.new("RGB", (400, 400), (250, 220, 205))
        img.paste(hair, (90, 120, 130, 150))
        assert not face_mole._on_skin(img, (109, 134), face, 2)


def test_character_json_field():
    assert CharacterConfig.from_dict({"prefix": "x", "face_mole": "Right"}).face_mole == "right"
    assert CharacterConfig.from_dict({"prefix": "x"}).face_mole == ""
