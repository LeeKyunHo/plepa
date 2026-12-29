"""다인(2girls 백합 / 3P) 프롬프트 조립, Regional Conditioning 그래프, 다인 Auto-QC 검증 테스트."""

from pathlib import Path
from PIL import Image

from plepa_engine import qa_validator
from plepa_engine.multi_character import (
    assemble_multi_character_prompts,
    assemble_pose_for_pair,
    extract_character_traits,
    is_multi_char_pose,
    merge_multi_character_negative,
)
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.generation_service import GenerationParams, GenerationService
from plepa_engine.services.pose_service import default_pose_service
from plepa_engine.workflow_templates import build_sdxl_workflow


def _load_aya_yur():
    aya = next(c for c, _ in default_character_service.resolve_characters("aya", roster="campus"))
    yur = next(c for c, _ in default_character_service.resolve_characters("yur", roster="campus"))
    return aya, yur


def test_multi_character_resolves_cross_hair_and_multi_girl_conflicts():
    aya, yur = _load_aya_yur()
    res = assemble_multi_character_prompts(
        [aya, yur],
        scene_prompt="two girls kissing intimately on bed, chest pressed together",
        include_male=False,
        nude=True,
    )
    assert "2girls" in res.global_positive
    assert "yuri" in res.global_positive
    assert len(res.regional_prompts) == 2
    assert "silver" in res.regional_prompts[0].prompt.lower()
    assert "black hair" in res.regional_prompts[1].prompt.lower()
    assert "1girl" not in res.regional_prompts[0].prompt.lower()
    assert "black hair" in res.regional_prompts[0].negative_prompt.lower()
    assert "long hair" in res.regional_prompts[0].negative_prompt.lower()
    assert "silver hair" in res.regional_prompts[1].negative_prompt.lower()
    assert "short hair" in res.regional_prompts[1].negative_prompt.lower()
    neg_low = res.negative_prompt.lower()
    for forbidden in ("2girls", "multiple girls", "multiple characters", "solo", "black hair", "long hair", "short hair"):
        assert forbidden not in neg_low, f"{forbidden} should be stripped from multi-char neg"
    assert "3girls" in neg_low and "extra girl" in neg_low
    assert "1boy" in neg_low
    assert "faceless" not in res.global_positive.lower()
    assert "bald" not in res.global_positive.lower()


def test_multi_character_3p_allows_one_boy_and_blocks_male_eyes():
    aya, yur = _load_aya_yur()
    res = assemble_multi_character_prompts(
        [aya, yur],
        scene_prompt="two girls kneeling side by side performing simultaneous oral service, looking up",
        include_male=True,
        male_prompt="(single cropped male partner:1.1), (male head out of frame:1.15), (bottomless male:1.15)",
        extra_neg="detailed male face, visible male eyes",
        nude=True,
    )
    pos_low = res.global_positive.lower()
    neg_low = res.negative_prompt.lower()
    assert "2girls, 1boy" in pos_low
    assert "1boy" not in neg_low
    assert "2boys" in neg_low
    assert "two penises" in neg_low
    assert "3girls" in neg_low
    assert "visible male eyes" in neg_low
    assert "detailed face" not in neg_low and "visible eyes" not in neg_low
    assert "faceless" not in pos_low


def test_extract_character_traits_strips_solo_and_fixed_expression():
    aya, _ = _load_aya_yur()
    clothed_traits = extract_character_traits(aya, nude=False).lower()
    assert "1girl" not in clothed_traits
    assert "solo" not in clothed_traits
    assert "cool calm expression" not in clothed_traits
    assert "white dress shirt" in clothed_traits


def test_workflow_adds_regional_conditioning_and_preserves_legacy_when_empty():
    aya, yur = _load_aya_yur()
    legacy_wf = build_sdxl_workflow(
        positive_prompt="1girl, solo",
        negative_prompt="lowres",
        output_prefix="test_legacy",
        seed=123,
    )
    assert not any(v.get("class_type") == "ConditioningSetAreaPercentage" for v in legacy_wf.values())

    res = assemble_multi_character_prompts(
        [aya, yur],
        scene_prompt="two girls hugging intimately on bed",
        include_male=False,
        nude=True,
    )
    reg_wf = build_sdxl_workflow(
        positive_prompt=res.global_positive,
        negative_prompt=res.negative_prompt,
        output_prefix="test_multi",
        seed=123,
        width=1216,
        height=832,
        regional_prompts=res.regional_prompts,
        detailer_positive_prompt=res.detailer_positive,
    )
    area_nodes = [v for v in reg_wf.values() if v.get("class_type") == "ConditioningSetAreaPercentage"]
    ts_nodes = [v for v in reg_wf.values() if v.get("class_type") == "ConditioningSetTimestepRange"]
    combine_nodes = [v for v in reg_wf.values() if v.get("class_type") == "ConditioningCombine"]
    assert len(area_nodes) == 4
    assert len(ts_nodes) == 4
    assert len(combine_nodes) == 4
    hooks = [v for v in reg_wf.values() if v.get("class_type") == "SEGSOrderedFilterDetailerHookProvider"]
    assert hooks and hooks[0]["inputs"]["take_count"] == 2


def test_qa_validator_expected_girls_2_yuri_and_3p(monkeypatch, tmp_path):
    img_path = tmp_path / "sample.png"
    Image.new("RGB", (512, 384), (210, 195, 190)).save(img_path)
    monkeypatch.setattr(qa_validator, "HAS_IMGUTILS", True)
    monkeypatch.setattr(qa_validator, "check_blur_aesthetic_and_burn", lambda **kwargs: None)

    def _mock_counts(persons=2, heads=2, faces=2, hands=4):
        monkeypatch.setattr(qa_validator, "detect_person", lambda _im: [((10, 10, 200, 350), "person", 0.9)] * persons)
        monkeypatch.setattr(qa_validator, "detect_heads", lambda _im: [((40, 20, 120, 110), "head", 0.9)] * heads)
        monkeypatch.setattr(qa_validator, "detect_faces", lambda _im: [((50, 30, 110, 100), "face", 0.9)] * faces)
        monkeypatch.setattr(qa_validator, "detect_hands", lambda _im: [((80, 150, 120, 190), "hand", 0.9)] * hands)

    # 1) 백합 2인 정상 통과
    _mock_counts(persons=2, heads=2, faces=2, hands=4)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=False, expected_girls=2,
        prompt="2girls, yuri, upper body", check_color_burn=False,
    )
    assert ok, reason

    # 2) 백합에서 1명으로 붕괴 시 탈락
    _mock_counts(persons=1, heads=1, faces=1, hands=2)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=False, expected_girls=2,
        prompt="2girls, yuri, upper body", check_color_burn=False,
    )
    assert not ok and "인원 부족" in reason

    # 3) 3P(여캐2 + 남캐1): 3명·손 6개 허용, 7개 차단
    _mock_counts(persons=3, heads=2, faces=2, hands=6)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=True, is_offscreen_partner=True,
        expected_girls=2, prompt="2girls, 1boy, head out of frame", check_color_burn=False,
    )
    assert ok, reason

    _mock_counts(persons=3, heads=2, faces=2, hands=7)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=True, is_offscreen_partner=True,
        expected_girls=2, prompt="2girls, 1boy, head out of frame", check_color_burn=False,
    )
    assert not ok and "손 증식" in reason

    # 4) 3P에서 남캐 head out of frame이 있어도 여캐 1명 붕괴(persons=1, faces=1)는 반드시 탈락
    _mock_counts(persons=1, heads=1, faces=1, hands=1)
    ok, reason, _ = qa_validator.validate_generated_image(
        img_path, is_solo_scene=False, is_two_person=True, is_offscreen_partner=True,
        expected_girls=2, prompt="2girls, 1boy, male head out of frame, partner head out of frame", check_color_burn=False,
    )
    assert not ok and "인원 부족" in reason


def test_pose_139_and_209_pair_assembly_and_all_exclusion(tmp_path):
    db_campus = default_pose_service.load_pose_db(engine="sdxl", roster="campus")
    assert "139" in db_campus and "209" in db_campus
    assert is_multi_char_pose(db_campus["139"]) and is_multi_char_pose(db_campus["209"])

    all_codes = default_pose_service.resolve_pose_codes("all", db_campus, roster="campus")
    assert "139" not in all_codes and "209" not in all_codes

    aya, yur = _load_aya_yur()
    res_f = assemble_pose_for_pair(aya, yur, db_campus["139"], bg_prompt="cozy bedroom")
    assert "2girls, 1boy" in res_f.global_positive
    assert len(res_f.regional_prompts) == 2

    kei = next(c for c, _ in default_character_service.resolve_characters("kei", roster="oto"))
    mik = next(c for c, _ in default_character_service.resolve_characters("mik", roster="oto"))
    res_o = assemble_pose_for_pair(kei, mik, db_campus["209"], bg_prompt="night room")
    assert "3boys, otokonoko" in res_o.global_positive
    assert "1girl" in res_o.negative_prompt and "4boys" in res_o.negative_prompt

    # co_char 미지정 시 다인 포즈 139 자동 스킵
    svc = GenerationService()
    skipped = svc.run_batch(GenerationParams(
        engine="sdxl",
        character_expr="aya", pose_expr="139", roster="campus",
        mock=True, auto_qc=False, out_dir=str(tmp_path),
    ), quiet=True)
    assert skipped == []

    # co_char=yur 지정 시 aya/02_h_scenes/aya_yur_139_W펠라.webp 생성
    results = svc.run_batch(GenerationParams(
        engine="sdxl",
        character_expr="aya", co_char="yur", pose_expr="139", roster="campus",
        mock=True, auto_qc=False, out_dir=str(tmp_path),
    ), quiet=True)
    assert len(results) == 1 and results[0].success
    assert results[0].image_path.name == "aya_yur_139_W펠라.webp"
    assert results[0].image_path.parent.name == "02_h_scenes"
    assert results[0].image_path.parent.parent.name == "aya"
