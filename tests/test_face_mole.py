"""얼굴 점 후처리: 설정 해석, 자리 계산과 역계산, 건너뛰는 조건, 원본 보존, 도구."""
import json
import math
from types import SimpleNamespace

import pytest
from PIL import Image

from plepa_engine import face_mole as fm
from plepa_engine.models import CharacterConfig
from plepa_engine.services.schemas import CharacterSchema
from scripts import face_mole_tool

EYES = [(100, 100, 150, 130), (200, 100, 250, 130)]
SKIN = (250, 220, 205)


def _pos(name, eyes=EYES):
    return fm.mark_position(eyes, fm.parse_marks(name)[0])


def test_parse_accepts_name_object_and_list():
    assert fm.parse_marks(None) == [] and fm.parse_marks("") == []
    assert fm.parse_marks("Right")[0] == fm.parse_marks("right_eye")[0]
    marks = fm.parse_marks(["left_cheek", {"at": "right_eye", "out": 0.1, "size": 1.5, "color": "#112233"}])
    assert [m.name for m in marks] == ["left_cheek", "right_eye"]
    assert (marks[1].out, marks[1].down, marks[1].size, marks[1].color) == (0.1, 0.37, 1.5, (17, 34, 51))


@pytest.mark.parametrize("bad", ["up", "right_nose", 3, {"at": "right_eye", "dx": 1}, {"at": "left_eye", "size": 9}, {"at": "left", "color": "zz"}])
def test_bad_config_is_rejected(bad):
    with pytest.raises(ValueError):
        fm.parse_marks(bad)
    with pytest.raises(ValueError):
        CharacterSchema.model_validate({"prefix": "x", "name": "x", "face_mole": bad})


def test_positions_are_mirrored_and_ordered():
    for place in fm.PRESETS:
        r, l = _pos(f"right_{place}"), _pos(f"left_{place}")
        assert r[1] == pytest.approx(l[1]) and r[0] + l[0] == pytest.approx(350)
        assert r[0] < 175 < l[0]
    assert _pos("right_eye")[1] < _pos("right_cheek")[1] < _pos("right_mouth")[1]


def test_position_follows_head_tilt():
    x, y = _pos("right", [(100, 100, 150, 130), (200, 130, 250, 160)])
    base, center = _pos("right"), (125, 115)
    assert math.dist((x, y), center) == pytest.approx(math.dist(base, center)) and x < base[0]


@pytest.mark.parametrize("place", list(fm.PRESETS))
def test_measure_is_inverse_of_position(place):
    tilted = [(100, 100, 150, 130), (200, 120, 245, 150)]
    mark = fm.parse_marks(f"left_{place}")[0]
    assert fm.measure_offset(tilted, mark, fm.mark_position(tilted, mark)) == pytest.approx((mark.out, mark.down))


@pytest.mark.parametrize("eyes", [
    EYES[:1], [(100, 100, 150, 130), (200, 100, 215, 130)], [(100, 100, 150, 130), (130, 300, 180, 330)],
])
def test_unclear_eyes_are_skipped(eyes):
    assert _pos("right", eyes) is None


def _save(tmp_path):
    p = tmp_path / "a.webp"
    Image.new("RGB", (400, 400), SKIN).save(p, "WEBP", quality=95)
    return p


def _item(path, solo=True):
    return SimpleNamespace(out_path=path, expected_girls=1, pose=SimpleNamespace(is_two_person=not solo))


@pytest.fixture
def detect(monkeypatch):
    import imgutils.detect as det
    state = {"faces": 1}
    monkeypatch.setattr(det, "detect_faces", lambda img: [((80, 40, 270, 260), "face", 0.9)] * state["faces"])
    monkeypatch.setattr(det, "detect_eyes", lambda img: [(b, "eye", 0.9) for b in EYES])
    return state


def test_apply_draws_every_mark_and_keeps_format(tmp_path, detect):
    p = _save(tmp_path)
    assert fm.apply_face_mole(_item(p), SimpleNamespace(face_mole=["right_eye", "left_mouth"]))
    with Image.open(p) as im:
        assert im.format == "WEBP" and im.size == (400, 400)
        for name in ("right_eye", "left_mouth"):
            assert sum(im.convert("RGB").getpixel(tuple(round(v) for v in _pos(name)))) < 450
    assert [f.name for f in tmp_path.iterdir()] == ["a.webp"]


@pytest.mark.parametrize("mole,solo,faces", [(None, True, 1), ("up", True, 1), ("right", False, 1), ("right", True, 2)])
def test_apply_leaves_file_untouched(tmp_path, detect, mole, solo, faces):
    detect["faces"] = faces
    p = _save(tmp_path)
    before = p.read_bytes()
    assert not fm.apply_face_mole(_item(p, solo), SimpleNamespace(face_mole=mole))
    assert p.read_bytes() == before


def test_covered_mark_is_skipped_but_others_are_drawn(detect):
    img = Image.new("RGB", (400, 400), SKIN)
    img.paste((40, 50, 90), (90, 120, 130, 145))
    _, done, skipped = fm.add_marks(img, fm.parse_marks(["right_eye", "left_eye"]))
    assert done == ["left_eye"] and skipped == ["right_eye 가려짐"]


def test_light_hair_is_not_skin():
    img = Image.new("RGB", (400, 400), SKIN)
    img.paste((200, 185, 225), (90, 120, 130, 150))
    assert not fm._on_skin(img, (109, 134), (80, 40, 270, 260), 2)


def test_character_json_keeps_setting():
    spec = [{"at": "right_eye", "size": 1.2}]
    assert CharacterConfig.from_dict({"prefix": "x", "face_mole": spec}).face_mole == spec
    assert CharacterConfig.from_dict({"prefix": "x"}).face_mole is None


def test_tool_measure_and_preview(tmp_path, detect, monkeypatch, capsys):
    _save(tmp_path)
    x, y = _pos("right_eye")
    coords = tmp_path / "c.json"
    coords.write_text(json.dumps({"coords": {"a.webp": {"eye": [x, y]}}}), encoding="utf-8")
    monkeypatch.setattr("sys.argv", ["t", "measure", "--images", str(tmp_path), "--coords", str(coords)])
    assert face_mole_tool.main() == 0
    assert '"out": 0.32, "down": 0.37' in capsys.readouterr().out
    before = (tmp_path / "a.webp").read_bytes()
    monkeypatch.setattr("sys.argv", ["t", "preview", "--images", str(tmp_path), "--mole", "right_eye,left_cheek", "--out", str(tmp_path / "s.png")])
    assert face_mole_tool.main() == 0
    assert (tmp_path / "s.png").exists() and (tmp_path / "a.webp").read_bytes() == before
