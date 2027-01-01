"""애니마 엔진: 설정 우선순위, 프롬프트 변환, 그래프 확인."""

from types import SimpleNamespace

import pytest

import plepa_engine.config as cfg
from plepa_engine import anima
from plepa_engine.services.pose_service import default_pose_service

SDXL_ONLY_NODES = {
    "CLIPSetLastLayer", "FreeU", "IPAdapterAdvanced", "IPAdapterUnifiedLoader",
    "ControlNetApplyAdvanced", "FaceDetailer",
}


def _params(**kw):
    base = dict(ckpt=None, width=None, height=None, steps=None, cfg=None, sampler=None, scheduler=None)
    return SimpleNamespace(**{**base, **kw})


def _classes(workflow):
    return [n["class_type"] for n in workflow.values()]


def test_model_name_check_separates_anima_from_animagine():
    assert anima.is_anima_checkpoint("UnholyDesireMixDarkSerenity_V3_Anima.safetensors")
    assert anima.is_anima_checkpoint("anima-aesthetic-v1.1.safetensors")
    assert not anima.is_anima_checkpoint("animagine-xl-4.0.safetensors")
    assert not anima.is_anima_checkpoint("anim8Draw_v70f.fp16.safetensors")
    assert not anima.is_anima_checkpoint("waiIllustriousSDXL_v170.safetensors")


def test_sdxl_checkpoint_is_rejected_before_generation():
    with pytest.raises(ValueError, match="애니마"):
        anima.resolve_checkpoint(_params(ckpt="waiIllustriousSDXL_v170.safetensors"), {})


def test_params_priority():
    conf = {"anima_steps": 24}
    assert anima.resolve_params(_params(), conf) == (832, 1216, 24, 4.0, "euler_ancestral", "normal")
    assert anima.resolve_params(_params(steps=16), conf)[2] == 16


def test_convert_positive_removes_break_duplicates_and_sdxl_triggers():
    out = anima.convert_positive(
        "unholy-aesthetic, masterpiece, smile, soft lighting BREAK 1girl, solo, smile, (red eyes, long hair:1.10)"
    )
    assert out == "masterpiece, best quality, safe, 1girl, solo, smile, soft lighting, (red eyes, long hair:1.10)"


def test_convert_positive_rewrites_artist_tags():
    out = anima.convert_positive("(artist:ratatatat74:0.90), (artist:marushin:0.95), 1girl, artist:@foo bar, smile")
    assert "artist:" not in out
    assert out.endswith("1girl, (@ratatatat74:0.90), (@marushin:0.95), @foo bar, smile")


@pytest.mark.parametrize("prompt, expected", [
    ("1girl, smile", ["(@ratatatat74:0.9)", "(@marushin:0.95)"]),
    ("1girl, (artist:foo:0.8)", ["(@foo:0.8)"]),
    ("1girl, artist:none", []),
])
def test_nova_adds_default_artists_unless_prompt_chooses(prompt, expected):
    """사용자가 고른 그림체(2026-12-30). 다른 모델에는 붙이지 않는다."""
    nova, _ = anima.convert_prompts(prompt, None, "", False, "NovaAnimeAL_v80_29B_Anima.safetensors")
    assert [t for t in nova.split(", ") if "@" in t] == expected
    assert "ratatatat74" not in anima.convert_prompts(prompt, None, "", False, "other_Anima.safetensors")[0]


@pytest.mark.parametrize("prompt, gloss, blocked, allowed", [
    ("1girl, fair skin, smile", True, ["wet clothes", "(shiny clothes:1.3)", "rain"], []),
    ("1girl, holding an umbrella", True, ["see-through"], ["rain", "water drops"]),
    ("1girl, leather skirt", True, ["wet clothes", "rain"], ["(shiny clothes:1.3)", "clothes highlights"]),
    ("1girl, matte skin", False, [], ["wet clothes"]),
    ("1girl, skin:none", False, [], ["wet clothes"]),
])
def test_nova_adds_skin_gloss_without_wetting_clothes(prompt, gloss, blocked, allowed):
    """젖은 듯한 피부 광택이 기본(2026-12-30 사용자 취향). 옷과 배경은 젖지 않아야 한다."""
    pos, neg = anima.convert_prompts(prompt, None, "", False, "NovaAnimeAL_v80_29B_Anima.safetensors")
    tags = neg.split(", ")
    assert ("dewy skin" in pos) is gloss and "skin:none" not in pos
    assert all(t in tags for t in blocked) and not any(t in tags for t in allowed)
    assert "dewy skin" not in anima.convert_prompts(prompt, None, "", False, "other_Anima.safetensors")[0]


def test_negative_is_short_and_keeps_small_chest_rule():
    assert "large breasts" in anima.build_negative(gender="otokonoko")
    assert "large breasts" not in anima.build_negative(gender="female")
    assert anima.build_negative("hat, ").endswith(", hat")


def test_workflow_has_separate_encoder_and_no_sdxl_nodes():
    wf = anima.build_anima_workflow("a", "b", "t", seed=7, loras=[("mna_anima.safetensors", 0.7)])
    classes = _classes(wf)
    assert {"CLIPLoader", "VAELoader", "LoraLoader", "KSamplerAdvanced", "SaveImage"} <= set(classes)
    assert not SDXL_ONLY_NODES & set(classes)
    sampler = next(n["inputs"] for n in wf.values() if n["class_type"] == "KSamplerAdvanced")
    assert (sampler["noise_seed"], sampler["steps"], sampler["cfg"], sampler["scheduler"]) == (7, 30, 4.0, "simple")


def test_last_part_runs_without_negative():
    """끝 구간은 CFG 1. 앞에서 남긴 노이즈를 그대로 이어받아야 그림이 깨지지 않습니다."""
    wf = anima.build_anima_workflow("a", "b", "t", seed=7)
    (first_id, first), (_, last) = [(k, n["inputs"]) for k, n in wf.items() if n["class_type"] == "KSamplerAdvanced"]
    assert (first["start_at_step"], first["end_at_step"], first["return_with_leftover_noise"], first["add_noise"]) == (0, 22, "enable", "enable")
    assert (last["start_at_step"], last["end_at_step"], last["cfg"], last["add_noise"]) == (22, 30, 1.0, "disable")
    assert last["latent_image"][0] == first_id and first["steps"] == last["steps"] == 30
    decode = next(n["inputs"] for n in wf.values() if n["class_type"] == "VAEDecode")
    assert wf[decode["samples"][0]]["inputs"]["start_at_step"] == 22


def test_single_sampler_when_there_is_nothing_to_skip():
    for options in ({"cfg": 1.0}, {"steps": 1}):
        assert "KSampler" in _classes(anima.build_anima_workflow("a", "b", "t", seed=7, **options))


def test_sdxl_loras_are_dropped():
    kept, dropped = anima.filter_loras([("mna_oc_v3.safetensors", 0.8), ("mna_anima.safetensors", 0.7)])
    assert kept == [("mna_anima.safetensors", 0.7)]
    assert dropped == ["mna_oc_v3.safetensors"]


def test_anima_uses_the_shared_pose_db():
    db = default_pose_service.load_pose_db(engine="anima")
    shared = {code: pose for code, pose in db.items() if pose.section not in ("pair_poses", "general_poses", "world_poses", "world_general_poses")}
    assert shared == default_pose_service.load_pose_db(engine="sdxl")


@pytest.mark.parametrize("ckpt, pale", [("X_Anima.safetensors", False), ("unholyDesireMixSinister_v90.safetensors", True)])
def test_pale_skin_is_not_added_behind_the_design(ckpt, pale):
    """피부색은 캐릭터 칸에서만 정합니다. SDXL 판의 자동 문구는 그대로 둡니다."""
    from plepa_engine.models import CharacterAppearance, CharacterConfig
    from plepa_engine.pipeline.context import PromptContext

    char = CharacterConfig(prefix="t", name="t", gender="female", appearance=CharacterAppearance("", "", ""), sdxl_positive="best quality BREAK 1girl")
    pose = next(iter(default_pose_service.load_pose_db(engine="sdxl").values()))
    ctx = PromptContext(char=char, pose=pose, checkpoint_name=ckpt)
    assert ("clean pale skin" in ctx.extra_quality_kws) is pale


NOVA_CKPT = "NovaAnimeAL_v80_29B_Anima.safetensors"


def test_nova_gets_its_recommended_settings_unless_chosen_otherwise():
    from plepa_engine.services.config_service import DEFAULT_CONFIG

    conf = {**DEFAULT_CONFIG, "anima_ckpt": NOVA_CKPT}
    assert anima.resolve_params(_params(), conf)[2:] == (30, 4.0, "euler_ancestral", "normal")
    old = {**DEFAULT_CONFIG, "anima_ckpt": "UnholyDesireMixDarkSerenity_V3_Anima.safetensors"}
    assert anima.resolve_params(_params(), old)[4:] == ("euler", "simple")
    assert cfg.DEFAULT_ANIMA_CKPT == NOVA_CKPT
    assert anima.resolve_params(_params(sampler="euler"), conf)[4] == "euler"
    assert anima.resolve_params(_params(), {**conf, "anima_steps": 24})[2] == 24


def test_nova_quality_words_go_first_without_duplicates():
    pos, neg = anima.convert_prompts("absurdres, 1girl, smile", "hat", "female", False, NOVA_CKPT)
    assert pos.startswith("masterpiece, best quality, score_9, score_8, score_7") and pos.count("absurdres") == 1
    assert "safe, 1girl, smile, shiny skin" in pos and "(@ratatatat74" in pos
    assert "score_1" in neg and "child" in neg and neg.endswith("hat")
    assert "score_" not in "".join(anima.convert_prompts("1girl", None, "female", False))


def test_29b_checkpoint_uses_converted_files():
    from plepa_engine.anima_profiles import matching_file

    assert matching_file(NOVA_CKPT, "mna_anima.safetensors") == "mna_anima_29b.safetensors"
    assert matching_file(NOVA_CKPT, "mna_anima_29b.safetensors") == "mna_anima_29b.safetensors"
    assert matching_file("UnholyDesireMixDarkSerenity_V3_Anima.safetensors", "mna_anima.safetensors") == "mna_anima.safetensors"


def test_sdxl_auto_bloat_is_stripped_while_explicit_tags_stay():
    """착의 성인 강제 단추 셔츠는 제거하고, 어두운 침실 무드 조명·땀·직접 적은 태그는 유지합니다."""
    raw = (
        "1girl, solo, light sweat, glistening skin, heavy blush, "
        "(moist glistening skin, sweaty skin:1.15), "
        "(dimly lit bedroom, moody intimate lighting, low-key atmospheric lighting:1.15), "
        "((wearing clothes, top on, fully buttoned shirt, buttoned clothes, covered breasts, covered chest:1.35))"
    )
    out = anima.convert_positive(raw, is_nude=True)
    assert "fully buttoned shirt" not in out
    assert "buttoned clothes" not in out
    for kept in ("light sweat", "glistening skin", "heavy blush", "moist glistening skin", "dimly lit bedroom"):
        assert kept in out


def test_closed_eyes_drops_open_eye_descriptions_only():
    """eyes closed 포즈에서는 캐릭터의 눈 묘사 태그를 빼고 open eyes를 막되, half-closed eyes와 mole under eye는 지킵니다."""
    closed_pos, closed_neg = anima.convert_prompts(
        "1boy, solo, (eyes closed:1.15), mole under eye, (large round emerald green eyes, soft sparkling eyes:1.15)",
        None, "otokonoko", False, NOVA_CKPT,
    )
    assert "eyes closed" in closed_pos and "mole under eye" in closed_pos
    assert "emerald green eyes" not in closed_pos and "sparkling eyes" not in closed_pos
    assert "open eyes" in closed_neg

    half_pos, half_neg = anima.convert_prompts(
        "1girl, solo, half-closed eyes, (rose red eyes:1.10)",
        None, "female", False, NOVA_CKPT,
    )
    assert "half-closed eyes" in half_pos and "rose red eyes" in half_pos
    assert "open eyes" not in half_neg


def test_from_behind_strips_front_cleavage_only():
    """뒤돌아보기 구도에서는 앞면 가슴골/네크라인 강조만 제거하고 의상·체형 태그는 유지합니다."""
    out = anima.convert_positive(
        "1girl, solo, (from behind:1.15), back view, looking back over shoulder, "
        "(large breasts, generous soft cleavage:1.15), "
        "(ivory blouse, sheer off-shoulder ivory silk blouse, deeply plunging neckline, generous cleavage:1.15)",
        is_nude=False,
    )
    assert "ivory blouse" in out and "large breasts" in out
    assert "deeply plunging neckline" not in out
    assert "cleavage" not in out

    front = anima.convert_positive(
        "1girl, solo, (ivory blouse, deeply plunging neckline, generous cleavage:1.15)",
        is_nude=False,
    )
    assert "deeply plunging neckline" in front and "generous cleavage" in front
