"""활성 로스터 전체 캐릭터×포즈 프롬프트에 모순·깨진 문법이 다시 생기지 않는지 검사한다.

로스터·포즈 코드를 고정하지 않고 실행 시점의 데이터에서 대상을 고른다 (본진 이식 시 데이터가 달라도 동작).
"""

import re
from typing import Callable, List, NamedTuple

import pytest

from plepa_engine.models import CharacterConfig, PoseEntry
from plepa_engine.pipeline.assembly import _HOURGLASS_RE
from plepa_engine.pipeline.constants import _H_SCENE_WET_SKIN_TAGS
from plepa_engine.pipeline.context import PromptContext
from plepa_engine.pipeline.negative_base import _WEDDING_NEG_STRIP_PATTERN, _strip_pose_furniture
from plepa_engine.pipeline.tags import _strip_tags_preserving_parens, balance_parens
from plepa_engine.prompt_builder import assemble_sdxl_prompt, resolve_pose_outfit_slot
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.pose_service import default_pose_service

# 실제 작품 전체의 프롬프트를 조립하므로 시간이 걸린다
pytestmark = [pytest.mark.works, pytest.mark.slow]


class PromptRow(NamedTuple):
    name: str
    char: CharacterConfig
    pose: PoseEntry
    pos: str
    neg: str


@pytest.fixture(scope="module")
def prompts() -> List[PromptRow]:
    rows = []
    for roster in default_character_service.list_rosters():
        poses = default_pose_service.load_pose_db(engine="sdxl", roster=roster)
        for char, _ in default_character_service.resolve_characters("all", roster):
            for code, pose in poses.items():
                pos, neg, _nude = assemble_sdxl_prompt(char, pose, bg_prompt="strong depth of field, cozy room, clean background")
                rows.append(PromptRow(f"{roster}/{char.prefix}_{code}", char, pose, pos, neg))
    if not rows:
        pytest.skip("활성 로스터에 캐릭터×포즈 조합이 없음")
    return rows


def _select(prompts: List[PromptRow], predicate: Callable[[PromptRow], bool], what: str) -> List[PromptRow]:
    rows = [row for row in prompts if predicate(row)]
    if not rows:
        pytest.skip(f"현재 데이터에 {what} 포즈가 없음")
    return rows


def test_parentheses_are_balanced(prompts):
    bad = [r.name for r in prompts if r.pos.count("(") != r.pos.count(")") or r.neg.count("(") != r.neg.count(")")]
    assert not bad, bad[:10]


def test_words_are_not_glued_to_figure(prompts):
    bad = [r.name for r in prompts if re.search(r"\b(?!con)[a-z]{3,}figure\b", r.pos)]
    assert not bad, bad[:10]


def test_removed_depth_of_field_leaves_no_fragment(prompts):
    assert not [r.name for r in prompts if re.search(r", strong,", r.pos)]


def test_wedding_does_not_wear_loungewear_or_block_the_dress(prompts):
    for r in _select(prompts, lambda r: resolve_pose_outfit_slot(r.pose) == "wedding", "웨딩 의상"):
        assert "wedding" in r.pos, r.name
        assert not re.search(r"loungewear|cotton cardigan|casual pants", r.pos), r.name
        assert not re.search(r"[,(] ?(?:one-piece dress|dress|long sleeves|white shirt|gloves)[,:)]", r.neg), r.name


def test_wet_skin_effects_only_in_steamy_scenes(prompts):
    """땀·젖은 피부 태그는 엔진이 H-씬으로 판정한 포즈에만 들어간다 (90차: 일반 입맞춤 장면에 붙던 문제)."""
    calm = _select(prompts, lambda r: not PromptContext(char=r.char, pose=r.pose).is_steamy_h_scene, "일반")
    wet = [tag.lower() for tag in _H_SCENE_WET_SKIN_TAGS]
    bad = [r.name for r in calm if any(tag in r.pos.lower() for tag in wet)]
    assert not bad, bad[:10]


def test_sofa_pose_is_not_blocked_by_negative(prompts):
    needs_sofa = lambda r: bool(re.search(r"\b(?:sofa|couch)\b", r.pose.prompt or "", re.IGNORECASE))
    for r in _select(prompts, needs_sofa, "소파"):
        assert not re.search(r"[,(] ?(?:sofa|couch)[,:)]", r.neg), r.name


@pytest.mark.parametrize("text, expected", [
    ("a, flawless hourglass figure, b", "a, flawless figure, b"),
    ("a, hourglass figure, b", "a, b"),
    ("a, (hourglass:1.3), b", "a, b"),
    ("a, hourglass shape, b", "a, b"),
])
def test_hourglass_removal_keeps_neighbours(text, expected):
    assert _HOURGLASS_RE.sub("", text) == expected


@pytest.mark.parametrize("text, expected", [
    ("a, b:1.2), c", "a, b, c"),
    ("(a, b, c", "a, b, c"),
    ("(a:1.2), (b, c:1.1)", "(a:1.2), (b, c:1.1)"),
    ("a, (:1.1), b", "a, , b"),
])
def test_balance_parens(text, expected):
    assert balance_parens(text) == expected


def test_furniture_is_released_only_when_the_pose_needs_it():
    neg = "(sofa, couch, chair:1.2), sofa bed"
    assert "couch" not in _strip_pose_furniture(neg, "sitting on sofa")
    assert "chair" in _strip_pose_furniture(neg, "sitting on sofa")
    assert _strip_pose_furniture(neg, "standing") == neg


def test_wedding_release_keeps_exposure_guards():
    neg = "(see-through dress, exposed sleeve, dress, long sleeves:1.2), cleavage, nude, maid dress"
    out = _strip_tags_preserving_parens(neg, _WEDDING_NEG_STRIP_PATTERN)
    for guard in ("see-through dress", "cleavage", "nude", "maid dress"):
        assert guard in out
    assert "long sleeves" not in out
