"""피할 말 점검, 최종 문구 미리 보기, 애니마 진단 검사."""

from dataclasses import replace

import pytest

from plepa_engine import anima_prompt_rules as rules
from plepa_engine.anima_preview import preview
from plepa_engine.anima_solo import load_general_entries
from plepa_engine.config import DATA_DIR
from plepa_engine.services import health_checks_anima as health

GUIDES = DATA_DIR.parent / "docs" / "애니마"
CLEAN = "1girl, solo, adult woman, long black hair, low ponytail, dark grey eyes, large breasts, narrow waist, black turtleneck sweater"


def test_every_rule_is_in_the_guides():
    """규칙을 더하면 사람이 읽는 표에도 적습니다."""
    character, pose = ((GUIDES / name).read_text(encoding="utf-8") for name in ("캐릭터_조립법.md", "포즈_제작법.md"))
    assert not [r.word for r in (*rules.CHARACTER_RULES, rules.OTOKONOKO_RULE) if f"`{r.word}" not in character]
    assert not [r.word for r in (*rules.SOLO_POSE_RULES, rules.WORLD_RULE) if f"`{r.word}" not in pose]


@pytest.mark.parametrize("extra,word", [
    ("pale skin", "pale skin"), ("warm skin", "warm skin"), ("(red dress:1.35)", "1.35"), ("gentle smile", "smile"), ("teenage girl", "teenage"),
])
def test_character_words_to_avoid(extra, word):
    assert rules.check_character_text(CLEAN) == []
    notes = rules.check_character_text(f"{CLEAN}, {extra}")
    assert len(notes) == 1 and word in notes[0]


def test_recommended_words_pass():
    assert rules.check_character_text(f"{CLEAN}, fair skin, warm skin tone, (blue scarf:1.2)") == []
    assert rules.check_character_text("1boy, flat chest, short silver hair, blue eyes, no large breasts", "otokonoko") == []
    assert "large breasts" in rules.check_character_text(CLEAN, "otokonoko")[0]
    assert len(rules.check_character_text("1girl, black hair")) == 1


def test_only_the_used_field_is_checked():
    assert rules.character_text("quality BREAK 1girl, red hair", "blue hair") == "1girl, red hair"
    assert rules.character_text("", "blue hair", "", "white shirt") == "blue hair, white shirt"


def test_prompt_is_built_in_order_without_repeats():
    built = rules.build_character_prompt("female", "long black hair, dark eyes", "adult woman, narrow waist", "white shirt, white shirt")
    assert built == "masterpiece, best quality BREAK 1girl, solo, adult woman, long black hair, dark eyes, narrow waist, white shirt"


def test_pose_words_to_avoid():
    pose = next(iter(load_general_entries().values()))
    assert rules.check_pose(pose) == []
    for prompt, word in (("scared, self hug", "hug"), ("smile, white shirt", "shirt"), ("sad smile", "sad smile"), ("standing, faceless male", "두 사람")):
        notes = rules.check_pose(replace(pose, prompt=prompt))
        assert len(notes) == 1 and word in notes[0]


def test_preview_matches_solo_and_pair_rules():
    poses, char = health._anima_poses(), health._sample("female")
    solo = preview(char, poses["U01"], "NovaAnimeAL_v80_29B_Anima.safetensors")
    assert "BREAK" not in solo.positive and "long brown hair" in solo.positive and not solo.regions
    world = next(p for c, p in poses.items() if c.startswith("R"))
    assert world.flags["world_place"].split(",")[0] in preview(char, world, "Nova_Anima.safetensors").positive
    pair = preview(char, poses["P05"], "Nova_Anima.safetensors")
    assert len(pair.regions) == 2 and "long brown hair" not in pair.positive


def test_health_checks_pass_and_report_real_problems(monkeypatch):
    results = health.run_anima_checks()
    assert [r.status for r in results] == ["PASS"] * 3, [(r.name, r.message, r.details) for r in results]
    grades = health.load_grades()
    first, second, *_ = grades
    changed = {**grades, first: {**grades[first], "stale": True}, "Z99": grades[first]}
    changed.pop(second)
    monkeypatch.setattr(health, "load_grades", lambda: changed)
    result = health.run_anima_checks()[1]
    text = " ".join(result.details)
    assert result.status == "WARN" and first in text and second in text and "Z99" in text


@pytest.mark.parametrize("online,files,status", [(False, [], "WARN"), (True, [], "FAIL"), (True, None, "PASS")])
def test_model_file_check(online, files, status):
    class Client:
        base_url = "http://test"

        def check_connection(self):
            return online

    class Everything(list):
        def __contains__(self, name):
            return True

    result = health.run_anima_checks(Client(), lambda *_: Everything() if files is None else files)[3]
    assert result.status == status


def test_pose_screen_filters():
    from plepa_gui.pages import anima_pose_view as view
    from plepa_gui.pages.pair_pose_picker import codes_of_grade, grade_options

    poses, grades = view.load_poses(), view.load_grades()
    assert view.filter_codes(poses, grades, "all", "all", "") == list(poses)
    assert set(view.group_options()) - {"all"} == {view.pose_group(p) for p in poses.values()}
    pairs = view.filter_codes(poses, grades, "pair", "all", "")
    assert pairs and all(c.startswith("P") for c in pairs)
    assert view.filter_codes(poses, {}, "all", "A", "") == []
    assert all(view.source_file(p).startswith("data/anima_poses/") and (DATA_DIR.parent / view.source_file(p)).is_file() for p in poses.values())
    assert all(codes_of_grade(key) for key in grade_options())
