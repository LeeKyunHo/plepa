"""애니마 세계관 포즈: 자료 규칙, 코드와 표현식, 배경·옷·부정 문구 적용."""

import json
import re
from types import SimpleNamespace

import pytest

from plepa_engine import anima_worlds as aw
from plepa_engine.anima_solo import load_general_entries
from plepa_engine.models import CharacterConfig
from plepa_engine.prompt_builder import assemble_sdxl_prompt
from plepa_engine.services.generation.plan import get_optimal_resolution_for_pose
from plepa_engine.services.pose_service import default_pose_service as svc

WORLDS = aw.load_worlds()
ENTRIES = aw.load_world_entries()
OWN = {c: p for c, p in ENTRIES.items() if p.section == aw.WORLD_SECTION}
_NOT_IN_MOTION = re.compile(
    r"\b(?:nude|naked|topless|lingerie|breasts?|1girl|1boy|hug\w*|shirt|dress|skirt|coat|jacket|hanbok|armor|simple background)\b", re.IGNORECASE)


def _char(**outfits):
    return CharacterConfig.from_dict({"prefix": "t", "gender": "female", "outfits": outfits,
                                      "sdxl_positive": "best quality BREAK 1girl, solo, adult, red hair, plain grey suit"})


def test_codes_follow_world_letter_and_order():
    for world in WORLDS.values():
        assert list(world["poses"]) == [f"{world['prefix']}{i:02d}" for i in range(1, len(world["poses"]) + 1)]
    assert len(ENTRIES) == len(OWN) + len(WORLDS) * len(load_general_entries())


def test_motion_has_no_clothes_people_or_exposure():
    """옷은 캐릭터 설정, 배경은 장소가 정합니다. 포즈 문구에 섞으면 다른 캐릭터에서 어긋납니다."""
    assert not {c: p.prompt for c, p in ENTRIES.items() if _NOT_IN_MOTION.search(p.prompt)}
    assert not [c for c, p in ENTRIES.items() if p.is_two_person]


def test_own_poses_have_scenes_and_unique_labels():
    labels = [p.label for p in ENTRIES.values()]
    assert len(labels) == len(set(labels))
    assert all(len(p.flags["scenes"]) >= 2 for p in OWN.values())


def test_expressions():
    db = svc.load_pose_db(engine="anima", roster="wardrobe_test")
    assert svc.resolve_pose_codes("fantasy", db) == list(WORLDS["fantasy"]["poses"])
    assert len(svc.resolve_pose_codes("noir_general", db)) == len(load_general_entries())
    assert svc.resolve_pose_codes("worlds", db) == sorted(OWN)
    assert svc.resolve_pose_codes("R01,ru23,K01..K02", db) == ["R01", "RU23", "K01", "K02"]
    assert not set(ENTRIES) & set(svc.resolve_pose_codes("all", db, roster="wardrobe_test"))
    assert not set(ENTRIES) & set(svc.load_pose_db(engine="sdxl", roster="wardrobe_test"))
    with pytest.raises(ValueError):
        svc.resolve_pose_codes("nowhere_general", db)


@pytest.mark.parametrize("code", ["M06", "L01", "LU32", "RU28"])
def test_place_is_always_in_prompt(code):
    """sofa, desk, wall 같은 낱말이 있어도 장소가 빠지지 않아야 합니다."""
    pose = ENTRIES[code]
    place = aw.fixed_background(pose)
    pos, _, nude = assemble_sdxl_prompt(_char(), pose, bg_prompt=place)
    assert place in pos and not nude


def test_world_outfit_is_used_only_when_character_has_it():
    pose = ENTRIES["R01"]
    plain, dressed = _char(), _char(fantasy="green travel cloak")
    assert aw.dress(pose, plain) is pose
    assert "green travel cloak" in assemble_sdxl_prompt(dressed, aw.dress(pose, dressed))[0]
    general = load_general_entries()["U01"]
    assert aw.dress(general, dressed) is general


def test_negative_background_and_size():
    pose = ENTRIES["KU05"]
    assert aw.negative_for(pose, "hat").endswith(", hat") and "modern" in aw.negative_for(pose, None)
    general = load_general_entries()["U05"]
    assert aw.negative_for(general, None) == "" and aw.fixed_background(general) is None
    assert get_optimal_resolution_for_pose(pose, 832, 1216) == (832, 1216)


def _world(**change):
    base = {"label": "시험", "prefix": "T", "default_place": "a", "places": {"a": {"label": "가", "prompt": "place a"}},
            "poses": {"T01": {"label": "손짓", "place": "a", "based_on": "U23", "prompt": "wind", "scenes": ["하나", "둘"]}}}
    return {**base, **change}


def test_new_world_file_is_enough(tmp_path):
    (tmp_path / "test.json").write_text(json.dumps(_world()), encoding="utf-8")
    entries = aw.load_world_entries(tmp_path)
    assert entries["T01"].prompt == "standing, reaching out hand toward viewer, gentle smile, cowboy shot, wind"
    assert aw.fixed_background(entries["TU01"]) == "place a"


@pytest.mark.parametrize("change", [{"prefix": "U"}, {"prefix": "tt"}, {"default_place": "b"}, {"general_places": {"U01": "b"}}])
def test_bad_world_file_is_rejected(tmp_path, change):
    (tmp_path / "test.json").write_text(json.dumps(_world(**change)), encoding="utf-8")
    with pytest.raises(ValueError):
        aw.load_worlds(tmp_path)


def test_duplicate_letter_is_rejected(tmp_path):
    for name in ("one", "two"):
        (tmp_path / f"{name}.json").write_text(json.dumps(_world()), encoding="utf-8")
    with pytest.raises(ValueError):
        aw.load_worlds(tmp_path)


def test_gui_options_put_own_poses_first():
    from plepa_gui.pages.pair_pose_picker import world_pose_options

    options = list(world_pose_options("noir").items())
    assert options[0][0] == "L01" and options[0][1].startswith("★") and options[-1][0].startswith("LU")
    assert aw.world_of(SimpleNamespace(flags=None)) == ""
