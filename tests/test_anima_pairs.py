"""tests/test_anima_pairs.py - 애니마 2~3인 포즈: 자료 무결성, 자리 배정, 프롬프트, 그래프 연결."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from PIL import Image

from plepa_engine.anima_outfit import short_outfit
from plepa_engine import anima, anima_pairs as ap
from plepa_engine.models import CharacterAppearance, CharacterConfig
from plepa_engine.services.generation.plan import get_optimal_resolution_for_pose
from plepa_engine.services.pose_service import default_pose_service

LIBRARY = ap.load_pair_entries()


def _char(prefix, gender="female", tags="long red hair, blue dress"):
    return CharacterConfig(prefix=prefix, name=prefix, gender=gender, appearance=CharacterAppearance("", "", ""), sdxl_positive=tags)


def _code(pose_id):
    return next(p for p in LIBRARY.values() if ap.pair_meta(p)["id"] == pose_id)


def _params(**kw):
    return SimpleNamespace(**{"dry_run": True, "mock": False, "controlnet": True, "controlnet_strength_scale": 1.0, **kw})


@pytest.mark.parametrize("code", sorted(LIBRARY))
def test_library_files_match_declared_size(code):
    meta = ap.pair_meta(LIBRARY[code])
    assert len(meta["slots"]) in (2, 3) and meta["status"] in ("ok", "check", "untested")
    for name in [meta["depth"]] + [s["mask"] for s in meta["slots"]]:
        with Image.open(ap.PAIR_POSE_DIR / name) as img:
            assert img.size == tuple(meta["size"])


def test_uploaded_file_names_are_unique():
    names = [n for p in LIBRARY.values() for n in [ap.pair_meta(p)["depth"]] + [s["mask"] for s in ap.pair_meta(p)["slots"]]]
    assert len(names) == len(set(names))


def test_pair_poses_only_for_anima_and_not_in_all():
    db = default_pose_service.load_pose_db(engine="anima", roster="wardrobe_test")
    assert set(LIBRARY) <= set(db)
    assert not set(LIBRARY) & set(default_pose_service.load_pose_db(engine="sdxl", roster="wardrobe_test"))
    assert not set(LIBRARY) & set(default_pose_service.resolve_pose_codes("all", db, roster="wardrobe_test"))
    assert set(default_pose_service.resolve_pose_codes("pairs", db)) == set(LIBRARY)


def test_cast_puts_default_partner_in_male_slot():
    cast, _ = ap.resolve_cast(_char("aaa"), [], _code("princess_carry"))
    assert [c.prefix for c in cast] == ["mob", "aaa"]


def test_cast_prefers_matching_body_and_reports_missing_people():
    pose = _code("trio_shoulders")
    cast, _ = ap.resolve_cast(_char("oto", "otokonoko"), [_char("aaa")], pose)
    assert [c.prefix for c in cast] == ["aaa", "mob", "oto"]
    cast, reason = ap.resolve_cast(_char("aaa"), [], pose)
    assert cast is None and "2명" in reason


def test_cast_without_male_changes_action_words():
    pose = _code("princess_carry")
    cast, _ = ap.resolve_cast(_char("aaa"), [_char("bbb")], pose)
    text = ap.assemble_pair_prompts(cast, pose).positive
    assert "2girls" in text and "woman carrying woman" in text and "1boy" not in text and "man carrying" not in text.replace("woman carrying", "")


def test_looks_stay_in_own_region_only():
    pose = _code("walk_hands")
    cast, _ = ap.resolve_cast(_char("aaa"), [], pose)
    prompts = ap.assemble_pair_prompts(cast, pose, bg_prompt="park")
    assert "red hair" not in prompts.positive and "park" in prompts.positive
    assert ["red hair" in text for text, _ in prompts.regions] == [False, True]
    assert "large breasts" not in prompts.negative_add and "animal ears" in prompts.negative_add


def test_otokonoko_does_not_force_flat_chest_text():
    pose = _code("princess_carry")
    cast, _ = ap.resolve_cast(_char("oto", "otokonoko"), [], pose)
    prompts = ap.assemble_pair_prompts(cast, pose)
    assert "flat chest" not in prompts.regions[1][0] and "otokonoko" in prompts.regions[1][0]
    assert "large breasts" in prompts.negative_add
    assert "man carrying otokonoko" in prompts.positive


def test_workflow_connects_every_region_and_depth():
    pose = _code("trio_shoulders")
    cast, _ = ap.resolve_cast(_char("aaa"), [_char("oto", "otokonoko")], pose)
    guides = ap.prepare_guides(ap.assemble_pair_prompts(cast, pose), pose, _params(), None)
    nodes = list(anima.build_anima_workflow("p", "n", "x", seed=1, guides=guides).values())
    kinds = [n["class_type"] for n in nodes]
    assert kinds.count("ConditioningSetMask") == kinds.count("ConditioningCombine") == 3
    apply_id, apply_node = next(
        (k, n) for k, n in anima.build_anima_workflow("p", "n", "x", seed=1, guides=guides).items()
        if n["class_type"] == "AnimaLLLiteApply"
    )
    samplers = [n for n in nodes if n["class_type"] == "KSamplerAdvanced"]
    assert len(samplers) == 2 and all(n["inputs"]["model"][0] == apply_id for n in samplers) and apply_node["inputs"]["end_percent"] == ap.DEPTH_END


def test_depth_follows_controlnet_options():
    pose = _code("dance")
    prompts = ap.assemble_pair_prompts(ap.resolve_cast(_char("aaa"), [], pose)[0], pose)
    assert ap.prepare_guides(prompts, pose, _params(controlnet=False), None).depth is None
    assert ap.prepare_guides(prompts, pose, _params(controlnet_strength_scale=0.5), None).depth.strength == 0.5


def test_pair_size_ignores_other_size_settings():
    assert get_optimal_resolution_for_pose(_code("trio_hug"), 832, 1216, user_specified=True) == (1216, 832)


def test_too_many_co_chars_is_an_error():
    with pytest.raises(ValueError):
        ap.resolve_co_chars("a,b,c", None, "default")
    assert ap.resolve_co_chars("mob", None, "default")[0].prefix == "mob"


def test_file_name_is_readable_by_gallery_and_differs_by_partner():
    from plepa_engine.reporter import asset_filename
    from plepa_gui.pages.gallery_parts.lightbox_actions import parse_char_and_pose_code

    params = SimpleNamespace(custom_pos=None, custom_neg=None)
    pose, names = _code("princess_carry"), []
    for co in ([], [_char("bbb")]):
        *_, pair, _people, prefix = ap.item_prompts(_char("aaa"), pose, co, params, "")
        names.append(asset_filename(prefix, pose.code, label=pair.file_label, naming="hybrid"))
    assert names[0] != names[1]
    assert {parse_char_and_pose_code(n) for n in names} == {("aaa", pose.code)}


@pytest.mark.parametrize("heads,hands,ok", [(2, 4, True), (3, 2, False), (1, 2, False), (2, 5, False)])
def test_pair_qc_counts_heads_not_bodies(monkeypatch, heads, hands, ok):
    from plepa_engine import qa_pairs

    found = {"heads": heads, "faces": 1, "hands": hands}
    monkeypatch.setattr(qa_pairs.qa, "configure_qa_runtime", lambda: None)
    monkeypatch.setattr(qa_pairs.qa, "HAS_IMGUTILS", True)
    monkeypatch.setattr(qa_pairs.qa, "_load_rgb_image", lambda image: image)
    for key, count in found.items():
        monkeypatch.setattr(qa_pairs.qa, f"detect_{key}", lambda _img, n=count: [((0, 0, 1, 1), "x", 0.9)] * n, raising=False)
    validate = qa_pairs.select_validator(_code("piggyback"), None)
    assert validate(image="x", is_solo_scene=False)[0] is ok


def test_other_poses_keep_the_original_qc():
    from plepa_engine.qa_pairs import select_validator

    def original(**_):
        return True, "", {}

    assert select_validator(SimpleNamespace(flags=None), original) is original


@pytest.mark.parametrize("outfit,short", [
    ("white shirt, black miniskirt", True), ("blue dress", True), ("blazer, trousers", True),
    ("sweater, long pleated skirt", False), ("floor-length dress", False), ("red evening gown", False),
])
def test_kneel_guide_follows_skirt_length(outfit, short):
    """긴 치마용 가이드에 짧은 치마를 입혀 다리가 꼬인 문제의 재발 방지(P18 제거 후 규칙 자체 검증)."""
    meta = {
        "id": "kneel_synth",
        "dir": str(ap.PAIR_POSE_DIR),
        "size": [832, 1216],
        "prompt": "proposal, man on one knee, holding hand of standing woman",
        "background": "living room",
        "depth": "anima_P18_depth.png",
        "slots": [
            {"role": "a", "body": "male", "action": "", "mask": "anima_P18_mask_A.png"},
            {"role": "b", "body": "female", "action": "", "mask": "anima_P18_mask_B.png"},
        ],
        "short_bottom": {"slot": 1, "depth": "anima_P18_short_depth.png", "mask": "anima_P18_short_mask_B.png"},
    }
    pose = SimpleNamespace(flags={ap.PAIR_FLAG_KEY: meta})
    prompts = ap.assemble_pair_prompts([ap.default_partner(), _char("kar", tags=outfit)], pose)
    guides = ap.prepare_guides(prompts, pose, _params(), None)
    expected = meta["short_bottom"] if short else {"depth": meta["depth"], "mask": meta["slots"][1]["mask"]}
    assert guides.depth.image_name == expected["depth"] and guides.regions[1][1] == expected["mask"]
    with Image.open(ap.PAIR_POSE_DIR / expected["mask"]) as img:
        assert img.size == tuple(meta["size"])


def test_dropped_poses_stay_out():
    assert not {"P10", "P11", "P18", "P20", "P28"} & set(LIBRARY)
    assert not {"feed", "lift_up"} & {ap.pair_meta(p)["id"] for p in LIBRARY.values()}


def test_otokonoko_shirt_stays_closed_unless_outfit_is_open():
    """납작한 가슴 문구 때문에 재킷 안 셔츠가 벌어지던 문제(2026-12-30)."""
    pose = _code("dance")

    def negative(tags, gender="otokonoko"):
        return ap.assemble_pair_prompts(ap.resolve_cast(_char("oto", gender, tags), [], pose)[0], pose).negative_add

    assert "open shirt" in negative("pink hair, leather jacket, white shirt")
    assert "open shirt" not in negative("pink hair, unbuttoned white shirt")
    assert "open shirt" not in negative("pink hair, white shirt", "female")


@pytest.mark.parametrize("hair, partner, applied", [
    ("black hair, single hair bun", None, True),
    ("brown hair in a low bun", None, True),
    ("dark blue hair, side updo", "black hair, neat chignon", True),
    ("long black hair", None, False),
    ("silver hair, half updo, hair bun", None, False),
    ("black hair, single hair bun", "long red hair", False),
])
def test_hair_up_goes_to_whole_prompt_only_when_everyone_wears_it(hair, partner, applied):
    """붙어 있는 포즈에서 묶은 머리가 풀리던 문제(2026-12-30). 머리 모양이 섞이면 전체 문구에 넣지 않는다."""
    pose = _code("trio_shoulders" if partner else "princess_carry")
    others = [_char("bbb", tags=partner)] if partner else []
    prompts = ap.assemble_pair_prompts(ap.resolve_cast(_char("aaa", tags=hair), others, pose)[0], pose)
    assert ("hair bun, hair up" in prompts.positive) is applied
    assert ("hair down" in prompts.negative_add) is applied


@pytest.mark.parametrize("others, applied", [([], True), ([("bbb", "male")], False), ([("bbb", "otokonoko")], False)])
def test_eyes_are_hidden_only_for_the_default_partner(others, applied):
    """기본 상대역의 눈이 자주 드러나던 문제(2026-12-30). 정식 남자 캐릭터의 눈까지 가리면 안 된다."""
    pose = _code("princess_carry")
    cast = ap.resolve_cast(_char("aaa"), [_char(p, gender=g) for p, g in others], pose)[0]
    prompts = ap.assemble_pair_prompts(cast, pose)
    assert ("male eyes covered by hair" in prompts.positive) is applied
    assert ("male eyes" in prompts.negative_add) is applied


@pytest.mark.parametrize("look, expected", [
    ("black hair, skin-tight light pink ribbed knit short-sleeved scoop neck bodycon mini dress, solid light pink dress", "light pink knit short-sleeved mini dress"),
    ("(black turtleneck sweater:1.2), long grey skirt, black heels", "black turtleneck sweater and long grey skirt"),
    ("white shirt, black necktie, black pencil skirt", "white shirt and black pencil skirt"),
    ("red hair, blue eyes", ""),
])
def test_outfit_is_shortened_for_the_whole_prompt(look, expected):
    assert short_outfit(look) == expected


def test_outfit_phrase_names_each_woman_but_not_men_or_trios():
    """2인 포즈에서 옷 색과 소매가 바뀌던 문제(2026-12-30). 여자 둘과 오토코노코 조합 8장에서 옷이 섞이지 않았다."""
    dress, knit = _char("aaa", tags="pink mini dress"), _char("bbb", tags="black sweater, grey skirt")
    boy = _char("ccc", gender="otokonoko", tags="grey hoodie")

    def positive(pose_id, char, others):
        pose = _code(pose_id)
        return ap.assemble_pair_prompts(ap.resolve_cast(char, others, pose)[0], pose).positive

    both = positive("princess_carry", dress, [knit])
    assert "woman in pink mini dress" in both and "woman in black sweater and grey skirt" in both and both.count("another woman in") == 1
    assert "hoodie" not in positive("princess_carry", dress, [boy])
    assert "woman in" not in positive("trio_shoulders", dress, [knit])


CLOSE = [c for c, p in LIBRARY.items() if "close" in ap.pair_meta(p)]


@pytest.mark.parametrize("code", CLOSE)
def test_full_body_pairs_are_drawn_closer_by_default(code, monkeypatch):
    """발끝까지 보이면 얼굴이 작아진다(2026-12-30 사용자 기준). 원래 화각은 환경 변수로 남긴다."""
    near = LIBRARY[code]
    assert ap.pair_size(near) == (1024, 1024) and "full body" not in ap.pair_meta(near)["prompt"]
    monkeypatch.setenv(ap.FULL_BODY_ENV, "1")
    full = ap.load_pair_entries()[code]
    assert ap.pair_size(full) == (832, 1216) and "full body" in ap.pair_meta(full)["prompt"]
    assert ap.pair_meta(full)["depth"] != ap.pair_meta(near)["depth"]


def test_poses_that_need_feet_stay_full_body():
    assert CLOSE and not {"P27"} & set(CLOSE)
