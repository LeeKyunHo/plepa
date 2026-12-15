"""작품별 포즈 팩 2단계: 프롬프트 조립 훅 회귀 테스트.

코어 DB의 번호·섹션·단어 추측 규칙에 걸리는 "함정 코드"로 가짜 팩을 만들어, 팩 포즈가 명시 필드만 따르는지 전수 확인한다.
"""

import re
from pathlib import Path

import pytest

from plepa_engine.models import CharacterConfig, PoseEntry
from plepa_engine.pipeline.pack_rules import PackOutfitError
from plepa_engine.prompt_builder import assemble_sdxl_prompt, is_nude_pose
from plepa_engine.services.pose_packs import build_pack_entries, validate_pack

# 코어 규칙이 번호로 특별 취급하는 코드들(땀·열기, 누드, 뒷모습, 다리, 착의 성인, 성인 네거티브, 로맨스 예외 등)
TRAP_CODES = (
    "024", "030", "033", "037", "038", "039", "043", "045", "060", "061", "062", "063", "064",
    "067", "071", "077", "079", "080", "084", "088", "118", "121", "125", "130", "150", "195", "209",
)
BG = "cozy modern cafe interior, warm window light"
DAILY_PROMPT = "solo focus, cowboy shot, sitting on sofa, hugging cushion, gentle smile, from behind"
STEAMY_TOKENS = ("sweat", "steam", "glistening", "moist", "wet skin", "water droplets")


def _char(**over):
    data = {
        "prefix": "tst", "name": "Test", "gender": "female",
        "appearance": {"face_and_hair": "long black hair, brown eyes", "physique": "adult woman, slim", "outfit": "white blouse, navy skirt"},
        "sdxl_positive": "1girl, solo, adult woman, long black hair, brown eyes, white blouse, navy skirt",
        "sdxl_negative": "lowres, bad hands, 1boy, male, exposed panties, see-through, pleated skirt, stockings",
        "outfits": {"casual": "grey hoodie, denim jeans", "date": "pastel blue one-piece dress"},
        "outfit_negatives": {"casual": "(hood up:1.2)"},
    }
    data.update(over)
    return CharacterConfig.from_dict(data)


def _pose_item(**over):
    item = {
        "label": "함정", "prompt": DAILY_PROMPT, "outfit": "casual", "scene": "daily", "people": "solo",
        "background": "always", "background_id": "cafe", "orientation": "portrait", "censor": "none", "stability": "stable",
    }
    item.update(over)
    return item


def _entries(poses):
    data = {"pack": "trap", "version": 1, "outfit_slots": ["casual", "date"], "backgrounds": {"cafe": BG}, "poses": poses}
    validate_pack(data, "trap", 1)
    return build_pack_entries(data, "trap", 1)


DAILY = _entries({code: _pose_item() for code in TRAP_CODES})


@pytest.mark.parametrize("code", TRAP_CODES)
def test_daily_pack_pose_ignores_number_traps(code):
    pose = DAILY[code]
    pos, neg, nude = assemble_sdxl_prompt(_char(), pose, bg_prompt=BG)
    p_low, n_low = pos.lower(), neg.lower()
    assert nude is False and not is_nude_pose(pose)
    assert "nude" not in p_low
    assert not any(t in p_low for t in STEAMY_TOKENS), "일상 팩 포즈에 땀·열기 문구"
    assert "grey hoodie" in p_low, "커스텀 의상 칸 문구 누락"
    assert "cafe interior" in p_low, "sofa 단어 때문에 배경이 빠짐"
    assert not re.search(r"\b(1boy|partner|faceless male)\b", p_low), "1인 포즈에 남성 인물 문구"
    assert "1boy" in n_low, "1인 포즈 남성 차단 네거티브 누락"
    assert "exposed panties" in n_low and "see-through" in n_low, "성인 네거티브 정제가 일상 포즈에 적용됨"
    assert "pleated skirt" in n_low and "stockings" in n_low, "테마 정제가 커스텀 칸 캐릭터 네거티브를 지움"
    assert "hood up" in n_low, "칸별 의상 네거티브 누락"
    assert "bottomless" in n_low, "착의 칸 하의 노출 차단 누락"
    assert "covered breasts" not in p_low, "착의 성인 장면 처리가 일상 포즈에 적용됨"
    assert "bad foot anatomy" not in n_low, "번호 기반 다리 방어가 적용됨"


def test_adult_pack_pose_gets_steamy_and_nude():
    pose = _entries({"001": _pose_item(scene="adult", outfit="nude", censor="required", background="none", background_id=None)})["001"]
    pos, neg, nude = assemble_sdxl_prompt(_char(), pose, bg_prompt=BG)
    assert nude is True and "completely nude" in pos.lower()
    assert any(t in pos.lower() for t in STEAMY_TOKENS)
    assert "cafe interior" not in pos.lower()


def test_pair_pack_pose_is_two_person_even_without_keywords():
    pose = _entries({"001": _pose_item(prompt="standing side by side, smiling", people="pair")})["001"]
    pos, neg, _ = assemble_sdxl_prompt(_char(), pose, bg_prompt=BG)
    n_low = neg.lower()
    assert re.search(r"\(solo:[0-9.]+\)", n_low), "2인 포즈에 solo 억제 네거티브 누락"
    assert not re.search(r"(?<![a-z(])1boy\b", n_low), "2인 포즈인데 남성 차단 네거티브가 남음"


def test_background_none_and_auto():
    poses = _entries({
        "001": _pose_item(background="none", background_id=None),
        "002": _pose_item(background="auto"),
        "003": _pose_item(background="auto", prompt="standing, waving"),
    })
    assert BG not in assemble_sdxl_prompt(_char(), poses["001"], bg_prompt=BG)[0]
    assert BG not in assemble_sdxl_prompt(_char(), poses["002"], bg_prompt=BG)[0]
    assert BG in assemble_sdxl_prompt(_char(), poses["003"], bg_prompt=BG)[0]


def test_missing_custom_slot_raises_only_for_pack():
    char = _char(outfits={"casual": "grey hoodie"})
    pose = _entries({"001": _pose_item(outfit="date")})["001"]
    with pytest.raises(PackOutfitError, match="date"):
        assemble_sdxl_prompt(char, pose, bg_prompt=BG)
    core = PoseEntry(code="020", section="poses", label="x", prompt="standing", required_outfit="date")
    assemble_sdxl_prompt(char, core, bg_prompt=BG)


def test_theme_slot_in_pack_keeps_theme_rules():
    pose = _entries({"001": _pose_item(outfit="swimsuit")})["001"]
    pos, neg, _ = assemble_sdxl_prompt(_char(), pose, bg_prompt=BG)
    assert "bikini" in pos.lower()
    assert "pleated skirt" not in neg.lower(), "공용 테마 칸은 기존처럼 테마 정제를 적용해야 함"


def test_otokonoko_romance_exemption_follows_scene():
    oto = _char(gender="otokonoko", sdxl_positive="1boy, otokonoko, long black hair")
    poses = _entries({
        "001": _pose_item(scene="romance", outfit="nude", censor="auto", background="none", background_id=None),
        "061": _pose_item(scene="adult", outfit="nude", censor="required", background="none", background_id=None),
    })
    assert "small erect penis" not in assemble_sdxl_prompt(oto, poses["001"])[0]
    assert "small erect penis" in assemble_sdxl_prompt(oto, poses["061"])[0]


def test_profile_merges_outfit_negatives():
    char = _char(profiles={"winter": {"outfit_negatives": {"casual": "(shorts:1.2)", "date": "(sleeveless:1.2)"}}})
    merged = char.with_profile("winter")
    assert merged.outfit_negatives == {"casual": "(shorts:1.2)", "date": "(sleeveless:1.2)"}
    assert char.outfit_negatives == {"casual": "(hood up:1.2)"}


def test_optional_fields_forwarded():
    pose = _entries({"001": _pose_item(mob_shadow=True, sort_order=5, target_gender="female",
                                       prompt_female="solo, waving, female", prompt_otokonoko="solo, waving, otokonoko")})["001"]
    assert pose.mob_shadow is True and pose.sort_order == 5 and pose.target_gender == "female"
    assert pose.prompt_female.endswith("female") and pose.prompt_otokonoko.endswith("otokonoko")


@pytest.mark.parametrize("field,value", [("sort_order", "5"), ("mob_shadow", 1), ("mob_tier", 7), ("target_gender", 3)])
def test_optional_field_type_errors(field, value):
    from plepa_engine.services.pose_packs import PosePackError

    with pytest.raises(PosePackError, match=field):
        _entries({"001": _pose_item(**{field: value})})


# ── 정적 가드: 번호 기반 분기가 새로 생기면 팩 우회 여부를 검토하도록 실패시킨다 ──
_ENGINE = Path(__file__).resolve().parents[1] / "plepa_engine"
_CODE_BRANCH_RE = re.compile(r"\.code in \(|code_str(?:_clean)?\s+(?:not\s+)?in\s+\(|code_num\s*[<>]=?|int\(entry\.code\)")
_KNOWN_CODE_BRANCHES = {
    "pipeline/defense.py": 4,
    "pipeline/negative_base.py": 1,
    "pipeline/scene_class.py": 0,
    "prompt_builder.py": 1,
}


@pytest.mark.parametrize("rel,expected", sorted(_KNOWN_CODE_BRANCHES.items()))
def test_code_number_branches_are_reviewed(rel, expected):
    found = len(_CODE_BRANCH_RE.findall((_ENGINE / rel).read_text(encoding="utf-8")))
    assert found == expected, f"{rel}: 코드 번호 분기 수가 {expected} → {found}. 새 분기는 팩 포즈(is_pack_pose) 우회를 넣고 이 표를 갱신하세요."


def test_traps_still_bite_core_poses():
    """대조군: 팩 표시가 없는 같은 번호 포즈는 기존 추측 규칙을 그대로 받는다(우회가 팩에만 적용됨을 확인)."""
    core = PoseEntry(code="038", section="poses", label="x", prompt=DAILY_PROMPT)
    pos, _neg, nude = assemble_sdxl_prompt(_char(), core, bg_prompt=BG)
    assert nude is True
    assert any(t in pos.lower() for t in STEAMY_TOKENS)
