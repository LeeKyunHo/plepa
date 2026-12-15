"""포즈 섹션·코드 기반 땀·열기 연출 장면 판별 회귀 테스트."""

from types import SimpleNamespace

import pytest

from plepa_engine.pipeline.scene_class import (
    DAILY_SECTIONS,
    STEAMY_SECTIONS,
    is_steamy_scene,
    pose_code_number,
)


def _pose(code, section):
    return SimpleNamespace(code=code, section=section)


@pytest.mark.parametrize("section", sorted(DAILY_SECTIONS))
def test_daily_section_ignores_high_code_number(section):
    assert is_steamy_scene(_pose("250", section)) is False
    assert is_steamy_scene(_pose("010", section)) is False


@pytest.mark.parametrize("section", sorted(STEAMY_SECTIONS))
def test_steamy_section_is_steamy_regardless_of_code(section):
    assert is_steamy_scene(_pose("005", section)) is True


def test_legacy_codes_stay_steamy_in_daily_section():
    assert is_steamy_scene(_pose("038", "poses")) is True
    assert is_steamy_scene(_pose("39", "poses")) is True


def test_unknown_section_falls_back_to_code_threshold():
    assert is_steamy_scene(_pose("059", "events")) is False
    assert is_steamy_scene(_pose("060", "events")) is True
    assert is_steamy_scene(_pose("C05", "wuxia_actions")) is False
    assert is_steamy_scene(_pose("", "")) is False


def test_section_match_is_case_and_space_insensitive():
    assert is_steamy_scene(_pose("120", " Daily_Events ")) is False
    assert is_steamy_scene(_pose("001", "ROMANCE")) is True


def test_pose_code_number():
    assert pose_code_number("C07") == 7
    assert pose_code_number(None) == 0
    assert pose_code_number("120") == 120


def test_prompt_context_delegates_to_scene_class():
    from plepa_engine.pipeline import context as ctx_mod

    assert ctx_mod.is_steamy_scene is is_steamy_scene
    assert "is_steamy_scene" in ctx_mod.PromptContext.__post_init__.__code__.co_names
