"""고정 소품(signature_accessories)이 부정 프롬프트와 충돌하지 않고 모든 장면에 들어가는지 검사한다."""

import re

import pytest

from plepa_engine.pipeline.assembly import _is_face_hair_accessory, _strip_accessory_negative_conflicts
from plepa_engine.pipeline.tags import normalize_tag
from plepa_engine.prompt_builder import assemble_sdxl_prompt
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.pose_service import default_pose_service


def test_strip_keeps_negatives_for_other_shapes():
    neg = "lowres, earrings, (stud earrings, drop earrings, single earring:1.2), bad hands"
    out = _strip_accessory_negative_conflicts(neg, ["(large gold hoop earrings, matching earrings:1.2)"])
    assert out == "lowres, (stud earrings, drop earrings, single earring:1.2), bad hands"


def test_strip_removes_exact_conflicts_inside_groups():
    neg = "lowres, ((hair ornament, hairpin:1.3)), red beret, beret, (earrings:1.3), bad"
    out = _strip_accessory_negative_conflicts(neg, ["(red beret:1.15)", "hairpin"])
    assert "beret" not in out
    assert "hairpin" not in out
    assert "hair ornament" in out
    assert "(earrings:1.3)" in out


def test_strip_without_accessories_is_noop():
    neg = "lowres, earrings, bad"
    assert _strip_accessory_negative_conflicts(neg, []) == neg


def _characters_with_accessories():
    """고정 소품이 있는 캐릭터를 실행 시점에 찾는다 (특정 로스터·캐릭터 이름을 적지 않는다)."""
    found = []
    for roster in default_character_service.list_rosters(include_legacy=True):
        for char, _ in default_character_service.resolve_characters("all", roster):
            if char.signature_accessories:
                found.append(pytest.param(roster, char, id=f"{roster}/{char.prefix}"))
    return found


@pytest.mark.works
@pytest.mark.parametrize("roster,char", _characters_with_accessories())
def test_signature_accessory_survives_every_pose(roster, char):
    poses = default_pose_service.load_pose_db(engine="sdxl", roster=roster)
    missing, broken = [], []
    for code, pose in poses.items():
        pos, neg, nude = assemble_sdxl_prompt(char, pose, bg_prompt="cozy room")
        kept = [a for a in char.signature_accessories if not nude or _is_face_hair_accessory(a)]
        cores = [normalize_tag(p) for acc in kept for p in acc.split(",")]
        low = pos.lower()
        if not all(core in low for core in cores if core):
            missing.append(code)
        if re.search(r"\b(?:stud|drop|dangle|hoop|mismatched|single)\s*[,)]", neg):
            broken.append(code)
    assert not missing, missing[:10]
    assert not broken, broken[:10]
