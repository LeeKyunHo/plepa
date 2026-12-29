"""애니마 엔진: 기본 엔진, 설정 우선순위, 프롬프트 변환, 그래프, SDXL 경로 분리 확인."""

from types import SimpleNamespace

import pytest

import plepa_engine.config as cfg
from plepa_engine import anima
from plepa_engine.controlnet import ControlNetSession
from plepa_engine.services import generation_service as gs
from plepa_engine.services.generation.plan import prepare_batch_plan, resolve_effective_sdxl_params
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
    assert not anima.is_anima_checkpoint(cfg.DEFAULT_SDXL_CKPT)


def test_sdxl_checkpoint_is_rejected_before_generation():
    with pytest.raises(ValueError, match="애니마"):
        anima.resolve_checkpoint(_params(ckpt=cfg.DEFAULT_SDXL_CKPT), {})


def test_params_priority_and_sdxl_settings_do_not_leak():
    conf = {"anima_steps": 24, "sdxl_steps": 99, "sdxl_cfg": 9.0, "sdxl_sampler": "dpmpp_2m"}
    assert anima.resolve_params(_params(), conf) == (832, 1216, 24, 4.0, "euler", "simple")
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


def test_negative_is_short_and_keeps_small_chest_rule():
    assert "large breasts" in anima.build_negative(gender="otokonoko")
    assert "large breasts" not in anima.build_negative(gender="female")
    assert anima.build_negative("hat, ").endswith(", hat")


def test_workflow_has_separate_encoder_and_no_sdxl_nodes():
    wf = anima.build_anima_workflow("a", "b", "t", seed=7, loras=[("mna_anima.safetensors", 0.7)])
    classes = _classes(wf)
    assert {"CLIPLoader", "VAELoader", "LoraLoader", "KSampler", "SaveImage"} <= set(classes)
    assert not SDXL_ONLY_NODES & set(classes)
    sampler = next(n["inputs"] for n in wf.values() if n["class_type"] == "KSampler")
    assert (sampler["seed"], sampler["steps"], sampler["cfg"], sampler["scheduler"]) == (7, 30, 4.0, "simple")


def test_sdxl_loras_are_dropped():
    kept, dropped = anima.filter_loras([("mna_oc_v3.safetensors", 0.8), ("mna_anima.safetensors", 0.7)])
    assert kept == [("mna_anima.safetensors", 0.7)]
    assert dropped == ["mna_oc_v3.safetensors"]


def test_anima_uses_the_shared_pose_db():
    db = default_pose_service.load_pose_db(engine="anima")
    shared = {code: pose for code, pose in db.items() if pose.section not in ("pair_poses", "general_poses", "world_poses", "world_general_poses")}
    assert shared == default_pose_service.load_pose_db(engine="sdxl")


def test_controlnet_is_disabled_only_for_anima():
    assert ControlNetSession.from_params(SimpleNamespace(engine="anima", controlnet=True), None).enabled is False
    assert ControlNetSession.from_params(SimpleNamespace(engine="sdxl", controlnet=True), None).enabled is True


@pytest.mark.parametrize("engine", ["anima", "sdxl"])
def test_plan_keeps_requested_engine(engine, monkeypatch):
    """캐릭터 JSON의 default_mode가 sdxl이어도 요청한 엔진이 유지됩니다."""
    from plepa_engine.services.character_service import default_character_service

    chars = default_character_service.list_characters()
    if not chars:
        pytest.skip("예시 캐릭터 없음")
    roster, schema = chars[0][0], chars[0][1]
    params = gs.GenerationParams(character_expr=schema.prefix, pose_expr="000", roster=str(roster), engine=engine, dry_run=True)
    plan = prepare_batch_plan(
        params=params, char_svc=default_character_service, pose_svc=default_pose_service,
        resolve_params_fn=resolve_effective_sdxl_params, comfy_client_cls=lambda host: None, quiet=True,
    )
    assert params.engine == engine
    assert anima.is_anima_checkpoint(plan.ckpt_name) is (engine == "anima")


def test_generation_params_follow_runtime_engine(monkeypatch):
    monkeypatch.setattr(cfg, "DEFAULT_ENGINE", "sdxl")
    assert gs.GenerationParams(character_expr="x").engine == "sdxl"
    monkeypatch.setattr(cfg, "DEFAULT_ENGINE", "anima")
    assert gs.GenerationParams(character_expr="x").engine == "anima"
