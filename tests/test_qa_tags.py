"""의상·구도 경고(qa_tags) 검증: 비교 규칙, 실패 시 동작, 기록 경로."""

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from PIL import Image

from plepa_engine import qa_tags
from plepa_engine.models import GenerationResult, GenerationTarget
from plepa_engine.reporter import print_batch_summary
from plepa_engine.services.generation import manifest, qc_runner

OFFICE = "standing, looking at viewer, cowboy shot BREAK 1girl, (pure white collared shirt:1.15), loose black necktie, (solid black pencil skirt:1.15), black pantyhose, black high heels"
GOOD = {
    "cowboy_shot": 0.8, "standing": 0.7, "looking_at_viewer": 0.9, "white_shirt": 0.9, "shirt": 0.9,
    "necktie": 0.8, "black_necktie": 0.7, "skirt": 0.9, "black_skirt": 0.9, "pencil_skirt": 0.8,
    "pantyhose": 0.9, "black_pantyhose": 0.8,
}


def warn(prompt=OFFICE, two_person=False, **changes):
    return qa_tags.compare_tags({**GOOD, **changes}, prompt, two_person=two_person)


def test_matching_image_has_no_warning():
    assert warn() == []


def test_missing_garment_is_reported():
    assert warn(necktie=0.01, black_necktie=0.0) == ["의상: 넥타이 안 보임"]


def test_wrong_color_is_reported():
    assert warn(black_skirt=0.02, red_skirt=0.8) == ["의상: 치마 색이 검은색이 아니라 빨간색으로 보임"]


def test_uncertain_color_is_not_reported():
    assert warn(black_skirt=0.02, red_skirt=0.3) == []


def test_lower_garments_ignored_in_upper_body_shot():
    hidden = {k: 0.0 for k in ("skirt", "black_skirt", "pencil_skirt", "pantyhose", "black_pantyhose")}
    assert warn(cowboy_shot=0.05, upper_body=0.9, **hidden) == []


def test_shoes_only_checked_in_full_body():
    assert warn() == []
    assert "의상: 신발 안 보임" in warn(full_body=0.9)


def test_wedding_dress_overrides_contradictory_clothes():
    phrases = qa_tags.split_phrases("(pure white bridal wedding dress, lace bodice:1.15) BREAK soft cotton cardigan, relaxed casual pants")
    assert [g.label for g, _ in qa_tags.expected_garments(phrases)] == ["웨딩드레스"]


def test_pants_under_dress_are_reported():
    prompt = "pure white bridal wedding gown BREAK relaxed casual pants"
    assert qa_tags.compare_tags({"wedding_dress": 0.9, "pants": 0.75}, prompt) == ["의상: 드레스 아래로 바지가 보임"]
    assert qa_tags.compare_tags({"wedding_dress": 0.9, "pants": 0.2}, prompt) == []


def test_standing_behind_desk_is_not_called_sitting():
    assert qa_tags.compare_tags({"sitting": 0.66, "standing": 0.05}, "standing by desk") == []


def test_shirt_does_not_count_as_knit():
    assert qa_tags.compare_tags({"shirt": 0.9, "white_shirt": 0.9}, "navy knit top") == ["의상: 니트 안 보임"]


def test_dress_shirt_is_not_a_dress():
    labels = [g.label for g, _ in qa_tags.expected_garments(qa_tags.split_phrases("white dress shirt, denim shorts"))]
    assert labels == ["셔츠·블라우스", "반바지"]


@pytest.mark.parametrize("prompt,tags,expected", [
    ("sitting on sofa", {"standing": 0.9}, "구도: 앉은 자세가 아님"),
    ("standing", {"sitting": 0.9}, "구도: 서 있는 자세가 아님"),
    ("looking at viewer", {"looking_down": 0.8}, "구도: 정면(보는 사람)을 바라보지 않음"),
    ("looking back over shoulder", {"from_front": 0.9}, "구도: 뒤돌아보는 모습이 아님"),
    ("crossed arms", {}, "구도: 팔짱을 끼지 않음"),
])
def test_pose_mismatch(prompt, tags, expected):
    assert qa_tags.compare_tags(tags, prompt) == [expected]


def test_ambiguous_pose_is_not_reported():
    assert qa_tags.compare_tags({}, "sitting on sofa, looking at viewer") == []


def test_two_person_scene_skips_pose():
    assert qa_tags.compare_tags({"standing": 0.9}, "sitting on sofa", two_person=True) == []


def test_failure_returns_none_instead_of_raising(monkeypatch, tmp_path):
    monkeypatch.setenv(qa_tags.TAG_QC_ENV, "1")

    def missing_model(_image):
        raise FileNotFoundError("model.onnx")

    monkeypatch.setattr(qa_tags, "read_tags", missing_model)
    path = tmp_path / "a.webp"
    Image.new("RGB", (8, 8)).save(path)
    assert qa_tags.find_tag_warnings(path, OFFICE) is None


def test_can_be_turned_off(monkeypatch, tmp_path):
    monkeypatch.setenv(qa_tags.TAG_QC_ENV, "0")
    monkeypatch.setattr(qa_tags, "read_tags", lambda _i: pytest.fail("꺼졌는데 실행됨"))
    assert qa_tags.find_tag_warnings(tmp_path / "a.webp", OFFICE) is None


def test_model_is_never_downloaded_automatically():
    source = Path(qa_tags.__file__).read_text(encoding="utf-8")
    assert source.count("hf_hub_download(TAGGER_REPO") == source.count("local_files_only=True)")


def _item(tmp_path):
    target = GenerationTarget(
        code="001", section="emotions", label="미소", assembled_prompt=OFFICE, is_nude=False,
        output_filename="a.webp", seed=1,
    )
    pose = SimpleNamespace(
        is_two_person=False, is_solo_scene=True, is_offscreen_partner=False, mob_tier=None,
        partner_pos=None, mob_shadow=False, prompt="smile", label="미소",
    )
    return SimpleNamespace(
        code="001", pose=pose, out_path=tmp_path / "a.webp", target=target,
        workflow={"1": {"inputs": {"seed": 1}}}, prefetched_prompt_id=None,
    )


def test_warning_does_not_change_verdict_or_retry(monkeypatch, tmp_path):
    monkeypatch.setattr(qc_runner, "find_tag_warnings", lambda *_a, **_k: ["의상: 치마 안 보임"])
    calls = []

    def generate_image(workflow, output_path, **_kw):
        calls.append(1)
        Path(output_path).write_bytes(b"x")

    result = qc_runner.execute_comfy_with_qc(
        client=SimpleNamespace(generate_image=generate_image), item=_item(tmp_path),
        char=SimpleNamespace(gender="female"),
        params=SimpleNamespace(auto_qc=True, max_retries=3, prompt_alert_threshold=2),
        validate_fn=lambda **_k: (True, "", {}), quiet=True,
    )
    assert (result.qc_passed, result.retries, len(calls)) == (True, 0, 1)
    assert result.qc_warnings == ["의상: 치마 안 보임"]


def test_warning_is_saved_and_kept_for_preserved_file(tmp_path, capsys):
    item = _item(tmp_path)
    char, params = SimpleNamespace(prefix="t", name="t"), SimpleNamespace(engine="sdxl", dry_run=False)

    def save(**kw):
        manifest.save_batch_manifest_atomic(tmp_path, char, "r", params, [GenerationResult(target=item.target, success=True, **kw)])
        return json.loads((tmp_path / "_batch_manifest.json").read_text(encoding="utf-8"))

    data = save(qc_warnings=["w"])
    assert data["qc_warning_count"] == 1 and data["qc_defect_count"] == 0
    assert save(skipped=True)["items"][0]["qc_warnings"] == ["w"]
    print_batch_summary("t", [GenerationResult(target=item.target, success=True, qc_warnings=["w"])], tmp_path, 1.0)
    assert "의상·구도·소품 확인 필요: 1개" in capsys.readouterr().out


@pytest.mark.parametrize("prompt,tags,expected", [
    ("(peace sign, v sign:1.15), wink", {"one_eye_closed": 0.9}, ["동작: 브이(V) 손동작 안 보임"]),
    ("peace sign", {"v": 0.9}, []),
    ("((pov holding viewer's hand:1.25))", {}, ["동작: 손잡기 안 보임"]),
    ("looking at viewer, smile", {}, []),
    ("sitting on sofa", {"sitting": 0.14, "lying": 0.74}, ["구도: 앉은 자세가 아님"]),
])
def test_missing_gesture_is_reported(prompt, tags, expected):
    assert qa_tags.compare_tags(tags, prompt) == expected


def test_gestures_are_checked_in_two_person_scene():
    assert qa_tags.compare_tags({}, "(princess carry:1.15)", two_person=True) == ["동작: 공주님 안기 안 보임"]
    assert qa_tags.compare_tags({"carrying": 0.9}, "(princess carry:1.15)", two_person=True) == []


@pytest.mark.parametrize("color,prompt,warned", [
    ((150, 190, 240), "standing, classroom", True),
    ((150, 190, 240), "city night view", False),
    ((230, 215, 195), "standing, classroom", False),
    ((225, 225, 225), "standing, white background", False),
])
def test_blue_cast(color, prompt, warned):
    assert bool(qa_tags.find_color_cast(Image.new("RGB", (64, 64), color), prompt)) is warned


def test_color_cast_is_added_to_warnings(monkeypatch, tmp_path):
    monkeypatch.setenv(qa_tags.TAG_QC_ENV, "1")
    monkeypatch.setattr(qa_tags, "read_tags", lambda _i: {})
    path = tmp_path / "blue.png"
    Image.new("RGB", (64, 64), (150, 190, 240)).save(path)
    assert qa_tags.find_tag_warnings(path, "smile") == ["색: 화면 전체가 푸르게 치우침"]


def test_skip_garments_omits_clothing_warnings_but_keeps_pose_and_gesture():
    prompt = "white shirt, pleated skirt, peace sign, sitting on sofa"
    tags = {"sitting": 0.10, "lying": 0.75}
    without_skip = qa_tags.compare_tags(tags, prompt, skip_garments=False)
    assert any(w.startswith("의상:") for w in without_skip)

    with_skip = qa_tags.compare_tags(tags, prompt, skip_garments=True)
    assert not any(w.startswith("의상:") for w in with_skip)
    assert "구도: 앉은 자세가 아님" in with_skip
    assert "동작: 브이(V) 손동작 안 보임" in with_skip


def test_qc_runner_skips_garment_warnings_for_nude_and_adult_sections(monkeypatch, tmp_path):
    from plepa_engine.services.generation import qc_runner

    recorded = []
    monkeypatch.setattr(
        qc_runner, "find_tag_warnings",
        lambda path, prompt, two_person=False, skip_garments=False: recorded.append((two_person, skip_garments)) or [],
    )
    for is_nude, section, exp_skip in ((True, "poses", True), (False, "h_scenes", True), (False, "poses", False)):
        item = SimpleNamespace(
            is_nude=is_nude,
            out_path=tmp_path / "a.png",
            pose=SimpleNamespace(is_two_person=False, mob_tier=0),
            target=SimpleNamespace(section=section, assembled_prompt="white shirt"),
        )
        qc_runner._collect_tag_warnings(item, quiet=True)
    assert recorded == [(False, True), (False, True), (False, False)]


def test_hair_tie_is_not_a_necktie():
    labels = {g.label for g, _ in qa_tags.expected_garments(qa_tags.split_phrases("(black satin ribbon hair tie:1.10), white shirt"))}
    assert "넥타이" not in labels and "셔츠·블라우스" in labels


def test_olive_cardigan_shown_red_is_color_mismatch():
    tags = {"cardigan": 0.85, "red_cardigan": 0.82, "cowboy_shot": 0.5}
    warnings = qa_tags.compare_tags(tags, "(olive green cardigan:1.25)")
    assert qa_tags.color_mismatches(warnings) == ["의상: 가디건 색이 초록색이 아니라 빨간색으로 보임"]
    assert qa_tags.color_mismatches(["의상: 치마 안 보임", "구도: 앉은 자세가 아님"]) == []
    assert qa_tags.color_mismatches(None) == []


def test_dark_grey_is_not_rerolled_as_black_when_uncertain():
    tags = {"skirt": 0.8, "black_skirt": 0.4, "cowboy_shot": 0.6}
    assert qa_tags.color_mismatches(qa_tags.compare_tags(tags, "charcoal grey pencil skirt")) == []
    assert qa_tags.color_mismatches(qa_tags.compare_tags({**tags, "black_skirt": 0.6}, "charcoal grey pencil skirt"))
    assert qa_tags.color_mismatches(qa_tags.compare_tags({"skirt": 0.8, "white_skirt": 0.4, "cowboy_shot": 0.6}, "grey skirt"))
