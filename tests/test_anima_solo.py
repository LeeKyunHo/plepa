"""애니마 1인 범용 포즈(U01~) 자료와 선택 표현식 검사."""

import re

from plepa_engine.anima_solo import load_general_entries
from plepa_engine.services.generation.plan import get_optimal_resolution_for_pose
from plepa_engine.services.pose_service import default_pose_service

LIBRARY = load_general_entries()
_NOT_GENERAL = re.compile(r"\b(?:nude|naked|topless|panties|lingerie|breasts?|book|phone|1girl|1boy|2girls)\b", re.IGNORECASE)


def test_library_is_filled_and_codes_are_ordered():
    assert len(LIBRARY) >= 30
    assert list(LIBRARY) == [f"U{i:02d}" for i in range(1, len(LIBRARY) + 1)]


def test_every_pose_has_scenes_and_unique_label():
    labels = [p.label for p in LIBRARY.values()]
    assert len(labels) == len(set(labels))
    assert all(len(p.flags["scenes"]) >= 2 for p in LIBRARY.values())


def test_prompts_have_no_props_people_or_exposure():
    """소품, 인원수, 노출은 범용 포즈에 넣지 않습니다. 생김새와 옷은 캐릭터 설정이 정합니다."""
    assert not {c: p.prompt for c, p in LIBRARY.items() if _NOT_GENERAL.search(p.prompt)}


def test_general_poses_only_for_anima_and_not_in_all():
    db = default_pose_service.load_pose_db(engine="anima", roster="wardrobe_test")
    assert set(LIBRARY) <= set(db)
    assert not set(LIBRARY) & set(default_pose_service.load_pose_db(engine="sdxl", roster="wardrobe_test"))
    assert not set(LIBRARY) & set(default_pose_service.resolve_pose_codes("all", db, roster="wardrobe_test"))
    assert default_pose_service.resolve_pose_codes("general", db) == sorted(LIBRARY)
    assert default_pose_service.resolve_pose_codes("U01..U03,P01", db) == ["U01", "U02", "U03", "P01"]


def test_missing_file_gives_empty_library(tmp_path):
    assert load_general_entries(tmp_path / "none.json") == {}


def test_general_poses_are_solo_and_portrait():
    """hug 같은 말이 들어가면 상대 남자가 자동으로 끼고, 가로로 뽑으면 몸을 숙이거나 눕습니다."""
    assert not [c for c, p in LIBRARY.items() if p.is_two_person]
    assert {get_optimal_resolution_for_pose(p, 832, 1216) for p in LIBRARY.values()} == {(832, 1216)}


def test_solo_poses_never_read_as_two_people():
    """`self hug`를 넣자 엔진이 포옹으로 읽고 상대 남자를 그려 넣었습니다(2026-12-30)."""
    from plepa_engine.services.pose_service import default_pose_service

    solo = [p for p in default_pose_service.load_pose_db(engine="anima").values() if p.section.endswith("general_poses")]
    assert solo and [p.code for p in solo if p.is_two_person] == []
    from dataclasses import replace

    assert replace(solo[0], prompt="scared, self hug").is_two_person
