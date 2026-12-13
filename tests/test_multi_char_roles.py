"""다인 영역 프롬프트(char_roles)의 상호작용 문구 분리 규칙 테스트."""

import pytest

from plepa_engine.multi_char_roles import (
    has_interaction,
    merge_moved_interactions,
    split_interaction_role,
    split_interaction_roles,
)


@pytest.mark.parametrize(
    "role, kept, moved",
    [
        ("on left side lying looking up, holding right friend hand with interlocked fingers",
         "on left side lying looking up", ["holding right friend hand with interlocked fingers"]),
        ("on left side hugging center friend arm and resting hand on his sweater",
         "on left side", ["hugging center friend arm and resting hand on his sweater"]),
        ("on left side sitting facing right holding hands with center friend",
         "on left side sitting facing right", ["holding hands with center friend"]),
        ("sitting facing left, hand touching friend cheek", "sitting facing left", ["hand touching friend cheek"]),
        ("(head on another's shoulder:1.1), smile", "smile", ["head on another's shoulder"]),
    ],
)
def test_interaction_phrases_leave_region(role, kept, moved):
    assert split_interaction_role(role) == (kept, moved)


@pytest.mark.parametrize(
    "role",
    [
        "on left side kneeling facing right toward center, looking up",
        "in center leaning forward facing left smiling warmly at left friend",
        "holding a cup, hands on lap, sitting",
        "on right side, arms crossed, looking at viewer",
    ],
)
def test_non_interaction_roles_unchanged(role):
    assert split_interaction_role(role) == (role, [])


def test_split_roles_keeps_count_and_dedupes_moved():
    roles = ("left, holding hands", "right, holding hands")
    cleaned, moved = split_interaction_roles(roles)
    assert cleaned == ("left", "right")
    assert moved == ["holding hands"]
    assert split_interaction_roles(None) == (None, [])


def test_merge_only_when_scene_lacks_interaction():
    assert merge_moved_interactions("2girls on sofa", ["holding hands"]) == "2girls on sofa, holding hands"
    scene = "2girls on sofa, (interlocked fingers:1.1)"
    assert has_interaction(scene)
    assert merge_moved_interactions(scene, ["holding hands"]) == scene
    assert merge_moved_interactions("2girls", []) == "2girls"


def test_assembler_strips_interaction_from_regions():
    from types import SimpleNamespace

    from plepa_engine.multi_character import assemble_multi_character_prompts

    chars = [
        SimpleNamespace(sdxl_positive=f"1girl, {hair} hair", sdxl_nude_positive=None, sdxl_negative="", character_negative="")
        for hair in ("black", "silver")
    ]
    res = assemble_multi_character_prompts(
        chars, scene_prompt="sitting on sofa", nude=False,
        char_roles=("on left side, holding friend hand", "on right side, holding friend hand"),
    )
    for spec in res.regional_prompts:
        assert "holding" not in spec.prompt.lower()
    assert "holding friend hand" in res.global_positive.lower()
