"""이야기 순서대로 뽑기: 포즈 고르기, 옷 갈아입히기, 틀린 장면 알리기, 다시 그리기 판단, 결과 페이지."""

import json
from types import SimpleNamespace

import pytest
from PIL import Image

from plepa_engine import anima_story as st
from plepa_engine import anima_story_render as rd
from plepa_engine.models import CharacterConfig, GenerationResult

DB = st.pose_db()
WORDS = st.scene_words(DB, "noir")


def _char(prefix, gender="female", **extra):
    return CharacterConfig.from_dict({
        "prefix": prefix, "name": f"{prefix} (Test)", "gender": gender, "sdxl_positive": "best quality BREAK 1girl, solo, red hair, plain grey suit",
        "appearance": {"face_and_hair": "red hair, green eyes, calm gaze", "physique": "tall", "outfit": "plain grey suit"},
        "outfit_negative": "coat", "outfits": {"noir": "trench coat"}, **extra})


class _Chars:
    def __init__(self, **chars):
        self.chars, self.asked = chars, []

    def resolve_characters(self, expr, roster=None):
        self.asked.append((expr, roster))
        return [(self.chars[expr], roster)]


SVC = _Chars(amy=_char("amy"), bea=_char("bea"), leo=_char("leo", "male"))


def _story(*cuts, **extra):
    return {"title": "시험 <이야기>", "world": "noir", "seed": 3, "places": {"hall": "indoors, marble hall"},
            "cast": {"amy": {"outfit": "blue coat"}, "bea": {}, "leo": {}}, "cuts": list(cuts), **extra}


def _plan(*cuts, **extra):
    story = _story(*cuts, **extra)
    return st.plan_cuts(story, st.load_cast(story, SVC), DB)


def test_story_outfit_replaces_clothes_and_fixed_expression():
    amy = st.load_cast(_story(), SVC)["amy"]
    assert "blue coat" in amy.sdxl_positive and "red hair" in amy.sdxl_positive and "tall" in amy.sdxl_positive
    assert "grey suit" not in amy.sdxl_positive and "gaze" not in amy.sdxl_positive
    assert amy.outfits == {"default": "blue coat"} and not amy.outfit_negative
    assert "grey suit" in SVC.chars["amy"].sdxl_positive  # 원본은 그대로


def test_no_outfit_keeps_original_look_without_world_clothes():
    """전용 포즈만 세계관 옷으로 바뀌면 한 이야기 안에서 옷이 들쭉날쭉해집니다."""
    bea = st.load_cast(_story(), SVC)["bea"]
    assert "grey suit" in bea.sdxl_positive and not bea.outfits


def test_costume_change_and_roster():
    story = _story(cast={"amy": {"outfit": "blue coat"}, "amy_gala": {"char": "amy", "outfit": "long gown", "roster": "spy"}})
    cast = st.load_cast(story, SVC)
    assert cast["amy_gala"].prefix == "amy" and "long gown" in cast["amy_gala"].sdxl_positive
    assert SVC.asked[-1] == ("amy", "spy")


def test_look_is_required_without_appearance():
    bare = CharacterConfig.from_dict({"prefix": "x", "gender": "female", "sdxl_positive": "1girl"})
    with pytest.raises(ValueError, match="look"):
        st.story_character(bare, {"outfit": "coat"})
    assert "blue hair, coat" in st.story_character(bare, {"outfit": "coat", "look": "blue hair"}).sdxl_positive


def test_scene_word_picks_unused_pose_first():
    cuts = _plan({"who": "amy", "scene": "이별"}, {"who": "amy", "scene": "이별"}, {"who": "bea", "scene": "이별"})
    assert [c.pose for c in cuts] == ["LU11", "LU25", "LU11"]


def test_prop_pose_is_not_used_in_another_place():
    """가로등 포즈가 술집에 나오지 않아야 합니다."""
    assert WORDS["기다림"][0] == "L03"
    assert _plan({"who": "amy", "scene": "기다림"})[0].pose == "L03"
    assert _plan({"who": "amy", "scene": "기다림", "place": "bar"})[0].pose.startswith("LU")
    assert _plan({"who": "amy", "scene": "기다림", "place": "hall"})[0].background == "indoors, marble hall"


def test_seed_stays_when_other_cuts_are_inserted():
    target = {"who": "amy", "scene": "의심", "text": "누구지?"}
    alone, pushed = _plan(target)[0], _plan({"who": "bea", "pose": "LU01"}, target)[1]
    assert alone.seed == pushed.seed and pushed.number == 2
    assert _plan({**target, "seed": 7})[0].seed == 7


@pytest.mark.parametrize("cut, message", [
    ({"who": "zoe", "pose": "LU01"}, "등장인물"),
    ({"who": "amy"}, "하나만"),
    ({"who": "amy", "pose": "LU01", "scene": "이별"}, "하나만"),
    ({"who": "amy", "pose": "RU01"}, "다른 세계관"),
    ({"who": "amy", "pose": "ZZ9"}, "없습니다"),
    ({"who": "amy", "scene": "잠수함"}, "쓸 수 있는 낱말"),
    ({"who": "amy", "pose": "LU01", "place": "moon"}, "쓸 수 있는 장소"),
    ({"who": ["amy", "bea"], "pose": "LU01"}, "1인용"),
    ({"who": "amy", "pose": "P05"}, "2인용"),
    ({"who": "amy", "pose": "LU01", "posse": 1}, "모르는 항목"),
])
def test_wrong_cut_is_reported_before_drawing(cut, message):
    with pytest.raises(ValueError, match=message):
        _plan(cut)


def test_pair_uses_every_lora():
    svc = _Chars(amy=_char("amy", lora={"name": "a_anima.safetensors", "weight": 0.8}), leo=_char("leo", "male", lora={"name": "l_anima.safetensors", "weight": 0.5}))
    story = _story({"who": ["amy", "leo"], "pose": "P05"}, {"who": ["amy", "mob"], "pose": "P05"}, cast={"amy": {}, "leo": {}})
    cast = st.load_cast(story, svc)
    pair, mob = st.plan_cuts(story, cast, DB)
    assert rd.lora_text(pair, cast) == "a_anima.safetensors:0.8,l_anima.safetensors:0.5"
    params = rd.cut_params(mob, cast, rd.Path("x"))
    assert params.co_char == "mob" and params.lora == "a_anima.safetensors:0.8"


def _fake_service(monkeypatch, tmp_path, fail=()):
    drawn = []

    class Service:
        def __init__(self, character_svc):
            pass

        def run_batch(self, params, quiet):
            drawn.append(params.pose_expr)
            if params.pose_expr in fail:
                return [GenerationResult(target=SimpleNamespace(), success=False, error_message="고장")]
            path = tmp_path / f"{len(drawn)}.webp"
            Image.new("RGB", (83, 121), "navy").save(path)
            return [GenerationResult(target=SimpleNamespace(), success=True, image_path=path, qc_warnings=["옷 색"])]

    monkeypatch.setattr(rd, "GenerationService", Service)
    return drawn


def _save(tmp_path, story):
    path = tmp_path / "demo.json"
    path.write_text(json.dumps(story, ensure_ascii=False), encoding="utf-8")
    return path


def test_only_changed_cuts_are_drawn_again(monkeypatch, tmp_path):
    drawn = _fake_service(monkeypatch, tmp_path)
    one, two = {"who": "amy", "pose": "LU01", "seed": 1, "text": "처음"}, {"who": "bea", "pose": "LU02", "seed": 2}
    path = _save(tmp_path, _story(one, two))
    rd.render_story(path, tmp_path / "out", char_svc=SVC)
    _save(tmp_path, _story({**two, "text": "순서와 글만 바뀜"}, one, {"who": "leo", "pose": "LU03"}))
    report = rd.render_story(path, tmp_path / "out", char_svc=SVC)
    assert drawn == ["LU01", "LU02", "LU03"]
    assert [r["pose"] for r in report["cuts"]] == ["LU02", "LU01", "LU03"] and not report["failed"]
    page = report["page"].read_text(encoding="utf-8")
    assert "시험 &lt;이야기&gt;" in page and page.index("순서와 글만 바뀜") < page.index("처음")
    assert report["sheet"].is_file() and report["cuts"][0]["warnings"] == ["옷 색"]


def test_failed_cut_is_reported_and_retried(monkeypatch, tmp_path):
    path = _save(tmp_path, _story({"who": "amy", "pose": "LU01"}, {"who": "amy", "pose": "LU02"}))
    _fake_service(monkeypatch, tmp_path, fail={"LU01"})
    report = rd.render_story(path, tmp_path / "out", char_svc=SVC)
    assert report["failed"] == [1] and [r["pose"] for r in report["cuts"]] == ["LU02"]
    drawn = _fake_service(monkeypatch, tmp_path)
    assert not rd.render_story(path, tmp_path / "out", char_svc=SVC)["failed"] and drawn == ["LU01"]


def test_example_story_can_be_planned():
    from plepa_engine.config import DATA_DIR
    from plepa_engine.services.character_service import default_character_service

    story = st.load_story(DATA_DIR / "anima_stories" / "example_cafe.json")
    cuts = st.plan_cuts(story, st.load_cast(story, default_character_service), DB)
    assert len(cuts) == len(story["cuts"]) and cuts[-1].act == "2. 이야기"


def test_plan_warns_about_risky_pair_poses():
    svc = _Chars(amy=_char("amy"), oto=_char("oto", "otokonoko"))
    story = _story({"who": ["oto", "amy"], "pose": "P11"}, {"who": ["oto", "mob"], "pose": "P05"}, {"who": ["amy", "mob"], "pose": "P03"},
                   {"who": "amy", "pose": "LU01"}, cast={"amy": {}, "oto": {}})
    cast = st.load_cast(story, svc)
    notes = [st.cut_notes(c, cast, DB) for c in st.plan_cuts(story, cast, DB)]
    assert "남자 자리" in notes[0][0] and notes[1] == [] and "맨다리" in notes[2][0] and notes[3] == []
