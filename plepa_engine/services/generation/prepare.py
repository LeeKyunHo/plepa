"""
plepa_engine.services.generation.prepare
캐릭터 작업 디렉터리/레퍼런스 준비 및 단일 포즈 워크플로우·GenerationTarget 조립 헬퍼.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Set, Tuple

from plepa_engine import anima, anima_pairs, anima_worlds, controlnet
from plepa_engine.checkpoint_service import CheckpointService
from plepa_engine.config import DEFAULT_REF_WEIGHT, PROJECTS_DIR
from plepa_engine.models import CharacterConfig, GenerationTarget, PoseEntry
from plepa_engine.multi_character import assemble_pose_for_pair, is_multi_char_pose
from plepa_engine.pipeline.pack_rules import pack_background_text, pack_subfolder
from plepa_engine.prompt_builder import assemble_sdxl_prompt, resolve_pose_outfit_slot
from plepa_engine.reporter import asset_filename, get_legacy_subfolder_for_code, get_subfolder_for_code
from plepa_engine.services.generation.outfit_refs import resolve_outfit_reference
from plepa_engine.services.generation.plan import BatchPlan
from plepa_engine.services.generation.qc_attempts import apply_regen_round, resolve_regen_round
from plepa_engine.services.generation_options import resolve_workflow_loras
from plepa_engine.workflow_templates import build_sdxl_workflow

_TWO_PERSON_TOKENS = (
    "1boy", "partner", "faceless male", "bald male", "kiss", "hug", "carry",
    "grab", "spooning", "blowjob", "missionary", "doggystyle", "cowgirl",
    "fellatio", "cunnilingus", "paizuri",
)


@dataclass
class PoseWorkItem:
    code: str
    pose: PoseEntry
    out_path: Path
    legacy_path: Path
    sub_out_dir: Path
    sub_origin_dir: Path
    legacy_sub_origin: Path
    is_nude: bool
    workflow: Dict[str, Any]
    target: GenerationTarget
    header_line: str = ""
    prefetched_prompt_id: Optional[str] = None
    expected_girls: int = 1
    char_hair_descs: Tuple[str, ...] = ()  # 다인 씬 캐릭터별 face_and_hair (머리색 QC용)
    pair_regions: Tuple[Tuple[str, Path], ...] = ()  # 애니마 다인 포즈의 (사람별 문구, 영역 그림)


def announce_pose_work_item(item: PoseWorkItem) -> None:
    """작업 항목 진행 헤더(`[idx/total] #code ...`)를 결과 접미사가 이어지도록 개행 없이 출력합니다."""
    print(item.header_line, end="", flush=True)


def resolve_char_workspace_and_ref(
    *,
    char_idx: int,
    total_chars: int,
    char: CharacterConfig,
    actual_roster: str,
    params: Any,
    asset_svc: Any,
    client: Any,
    quiet: bool,
    projects_dir: Optional[Path] = None,
) -> Tuple[Path, Path, Optional[str], float]:
    """캐릭터별 출력/원본 디렉터리를 준비하고 IP-Adapter 레퍼런스를 탐색·업로드합니다."""
    eff_projects_dir = projects_dir or PROJECTS_DIR
    base_asset_root = (Path(params.out_dir) / actual_roster) if params.out_dir else (eff_projects_dir / actual_roster / "assets")
    if params.ckpt_tag:
        output_dir = base_asset_root / char.prefix / f"ckpt_{params.ckpt_tag}"
        origin_dir = base_asset_root / f"{char.prefix}_origin" / f"ckpt_{params.ckpt_tag}"
    else:
        output_dir = base_asset_root / char.prefix
        origin_dir = base_asset_root / f"{char.prefix}_origin"
    output_dir.mkdir(parents=True, exist_ok=True)

    if not quiet:
        print(f"\n▶ [{char_idx}/{total_chars}] {char.name} ({char.prefix}) [로스터: {actual_roster}]")
        if params.out_dir:
            print(f"  별도 출력 폴더: {output_dir}")
        elif params.ckpt_tag:
            print(f"  저장 위치: assets/{char.prefix}/ckpt_{params.ckpt_tag}/")
        if params.bg:
            print(f"  즉석 배경: '{params.bg}' 적용")
        elif params.bg_preset and params.bg_preset not in ("default", "auto", ""):
            print(f"  배경 프리셋: '{params.bg_preset}' 고정 적용")
        else:
            print("  배경 프리셋: 포즈별 자동 매핑(Auto) 적용")

    ref_file_name = None
    if anima.is_anima(params.engine):
        return output_dir, origin_dir, None, 0.0
    ref_weight = params.ref_weight if params.ref_weight is not None else getattr(char, "ref_weight", DEFAULT_REF_WEIGHT)
    if not params.no_ref and ref_weight > 0.0:
        ref_path = asset_svc.find_reference_image(char.prefix, actual_roster, custom_path=params.ref_image)
        if ref_path:
            if not params.dry_run and not params.mock and not params.censor_only:
                try:
                    ref_file_name = client.upload_image(ref_path)
                except Exception as ue:
                    if not quiet:
                        print(f"  [경고] 레퍼런스 업로드 실패 ({ue}) - 순수 프롬프트로 진행")
                    ref_file_name = None
            else:
                ref_file_name = ref_path.name
            if not quiet:
                print(f"  IP-Adapter: '{ref_path.name}' 적용 (가중치: {ref_weight:.2f})")
        elif not quiet:
            print("  IP-Adapter: 레퍼런스 이미지 없음 (순수 프롬프트 생성)")
    elif not quiet:
        print("  IP-Adapter: 비활성화 (순수 고화질 프롬프트 생성)")

    return output_dir, origin_dir, ref_file_name, ref_weight


def _resolve_3track_paths(
    output_dir: Path,
    origin_dir: Path,
    prefix: str,
    code: str,
    label: str,
    naming: str,
    subfolder_override: Optional[str] = None,
) -> Tuple[Path, Path, Path, Path, Path]:
    subfolder = subfolder_override or get_subfolder_for_code(code)
    sub_out_dir = output_dir / subfolder
    sub_origin_dir = origin_dir / subfolder
    out_name = asset_filename(prefix, code, label=label, naming=naming)
    legacy_name = asset_filename(prefix, code, naming="code")

    legacy_subfolder = subfolder_override or get_legacy_subfolder_for_code(code)
    legacy_sub_out = output_dir / legacy_subfolder
    legacy_sub_origin = origin_dir / legacy_subfolder

    out_path = next(
        (c for c in (sub_out_dir / out_name, legacy_sub_out / out_name, output_dir / out_name) if c.exists()),
        None,
    )
    if out_path is None:
        sub_out_dir.mkdir(parents=True, exist_ok=True)
        out_path = sub_out_dir / out_name

    legacy_path = next(
        (c for c in (sub_out_dir / legacy_name, legacy_sub_out / legacy_name, output_dir / legacy_name) if c.exists()),
        sub_out_dir / legacy_name,
    )
    return out_path, legacy_path, sub_out_dir, sub_origin_dir, legacy_sub_origin


def _apply_seed_override_to_workflow(workflow: Dict[str, Any], seed_val: int) -> None:
    for node_data in workflow.values():
        if isinstance(node_data, dict) and "inputs" in node_data:
            inp = node_data["inputs"]
            if "seed" in inp:
                inp["seed"] = seed_val
            elif "noise_seed" in inp:
                inp["noise_seed"] = seed_val


def _assemble_item_prompts(
    char: CharacterConfig,
    pose: PoseEntry,
    effective_bg_prompt: str,
    plan: BatchPlan,
    params: Any,
) -> Tuple[str, str, bool, Optional[Any], Optional[str], int, str]:
    if anima_pairs.pair_meta(pose):
        return anima_pairs.item_prompts(char, pose, plan.co_chars, params, effective_bg_prompt)
    co_char = getattr(plan, "co_char", None)
    if is_multi_char_pose(pose) and co_char is not None:
        mres = assemble_pose_for_pair(
            char, co_char, pose, bg_prompt=effective_bg_prompt,
            custom_pos=params.custom_pos, custom_neg=params.custom_neg,
        )
        is_nude = resolve_pose_outfit_slot(pose) == "nude"
        return (
            mres.global_positive, mres.negative_prompt, is_nude,
            mres.regional_prompts, mres.detailer_positive, mres.expected_girls,
            f"{char.prefix}_{co_char.prefix}",
        )
    pos, neg, is_nude = assemble_sdxl_prompt(
        char, anima_worlds.dress(pose, char), bg_prompt=effective_bg_prompt,
        custom_pos=params.custom_pos, custom_neg=params.custom_neg, checkpoint_name=plan.ckpt_name, artist_tags=getattr(plan, "artist_tags", ""),
    )
    return pos, neg, is_nude, None, None, 1, char.prefix


def _multi_char_hair_descs(char: CharacterConfig, plan: BatchPlan, expected_girls: int) -> Tuple[str, ...]:
    co_char = getattr(plan, "co_char", None)
    if expected_girls < 2 or co_char is None:
        return ()
    return tuple(str(getattr(getattr(c, "appearance", None), "face_and_hair", "") or "") for c in (char, co_char))


def _resolve_ref_mode(pose: PoseEntry, is_nude: bool, uses_outfit_ref: bool) -> str:
    """레퍼런스를 그림 전체(full)에 쓸지 얼굴 보정(face_only)에만 쓸지 정합니다."""
    p_low = pose.prompt.lower()
    if any(kw in p_low for kw in _TWO_PERSON_TOKENS):
        return "face_only"
    if uses_outfit_ref:
        return "full"
    if is_nude or resolve_pose_outfit_slot(pose) != "default" or pose.section not in ("emotions", "genit_emotions"):
        return "face_only"
    return "full"


def _workflow_seed(workflow: Dict[str, Any]) -> Any:
    """워크플로우에서 처음 나오는 seed(또는 noise_seed) 값을 돌려줍니다. 없으면 None."""
    for node_data in workflow.values():
        if isinstance(node_data, dict) and "inputs" in node_data:
            inp = node_data["inputs"]
            if "seed" in inp:
                return inp["seed"]
            if "noise_seed" in inp:
                return inp["noise_seed"]
    return None


def _resolve_background(code: str, pose: PoseEntry, roster: str, params: Any, bg_svc: Any, pose_bg_svc: Any) -> str:
    """배경 우선순위: 즉석 배경 > 고정 프리셋 > 팩·다인 포즈의 배경 > 포즈별 자동 매핑."""
    if params.bg:
        return params.bg.strip()
    if params.bg_preset and params.bg_preset not in ("default", "auto", ""):
        return bg_svc.get_preset(roster, key=params.bg_preset, engine="sdxl")
    pack_text = pack_background_text(pose)
    if pack_text is not None:
        return pack_text
    own_background = anima_worlds.fixed_background(pose)
    if own_background is not None:
        return own_background
    return bg_svc.get_preset(roster, key=pose_bg_svc.get_background_for_pose(roster, code), engine="sdxl")


def build_pose_work_item(
    *,
    idx: int,
    total_char_codes: int,
    code: str,
    pose: PoseEntry,
    char: CharacterConfig,
    actual_roster: str,
    output_dir: Path,
    origin_dir: Path,
    ref_file_name: Optional[str],
    ref_weight: float,
    existing_manifest_seeds: Dict[str, Any],
    plan: BatchPlan,
    params: Any,
    bg_svc: Any,
    pose_bg_svc: Any,
    get_opt_res_fn: Callable[..., Tuple[int, int]],
    compute_det_seed_fn: Callable[[str, str], int],
    quiet: bool,
    existing_regen_rounds: Optional[Dict[str, int]] = None,
    existing_qc_failed: Optional[Set[str]] = None,
) -> PoseWorkItem:
    """단일 포즈의 3-Track 경로·배경·프롬프트·시드·워크플로우·Target을 조립합니다."""
    effective_bg_prompt = _resolve_background(code, pose, actual_roster, params, bg_svc, pose_bg_svc)
    pos_prompt, neg_prompt, is_nude, regional_prompts, detailer_pos, expected_girls, file_prefix = _assemble_item_prompts(
        char, pose, effective_bg_prompt, plan, params
    )
    is_anima = anima.is_anima(params.engine)
    if is_anima:
        pair = regional_prompts if anima_pairs.pair_meta(pose) else None
        pos_prompt, neg_prompt = anima.convert_prompts(
            pos_prompt, neg_prompt if pair else anima_worlds.negative_for(pose, params.custom_neg), "" if pair else char.gender, is_nude, plan.ckpt_name
        )
    ckpt_profile = CheckpointService().get_profile_for_checkpoint(plan.ckpt_name)
    ckpt_settings = ckpt_profile.recommended_settings or {}
    if not is_anima and ckpt_settings.get("own_quality_tags") and ckpt_profile.quality_negative:
        neg_prompt = f"{ckpt_profile.quality_negative.strip(' ,')}, {neg_prompt}"
    use_freeu = bool(params.freeu) and ckpt_settings.get("freeu", True) is not False
    out_path, legacy_path, sub_out_dir, sub_origin_dir, legacy_sub_origin = _resolve_3track_paths(
        output_dir, origin_dir, file_prefix, code, getattr(regional_prompts, "file_label", pose.label), params.naming, subfolder_override=pack_subfolder(pose)
    )
    eff_ref_name = None if regional_prompts else ref_file_name

    outfit_ref_name = None if (regional_prompts or is_anima) else resolve_outfit_reference(char, pose, actual_roster, plan, params, ref_weight)
    eff_ref_name = outfit_ref_name or eff_ref_name
    ref_mode = _resolve_ref_mode(pose, is_nude, bool(outfit_ref_name))

    eff_w, eff_h = get_opt_res_fn(
        pose, plan.width, plan.height, engine="sdxl",
        user_specified=(params.width is not None or params.height is not None),
    )
    code_key = str(code).strip()
    sdxl_seed = params.seed if params.seed is not None else -1
    if sdxl_seed < 0 and params.reuse_seed and code_key in existing_manifest_seeds:
        sdxl_seed = existing_manifest_seeds[code_key]
    elif sdxl_seed < 0 and params.deterministic_pose_seed:
        sdxl_seed = compute_det_seed_fn(code, char.prefix)

    loras = resolve_workflow_loras(char, params)
    if is_anima:
        guides = anima_pairs.prepare_guides(pair, pose, params, plan.client) if pair else None
        controlnets = [guides.depth] if guides and guides.depth else []
        workflow = anima.build_item_workflow(plan, params, loras, pos_prompt, neg_prompt, f"{file_prefix}_{code}",
                                             sdxl_seed, (eff_w, eff_h), announce=idx == 1 and not quiet, guides=guides)
    else:
        controlnets = controlnet.resolve_for_plan(plan, pose)
        workflow = build_sdxl_workflow(
            positive_prompt=pos_prompt, negative_prompt=neg_prompt,
            output_prefix=f"{file_prefix}_{code}", seed=sdxl_seed,
            width=eff_w, height=eff_h, steps=plan.steps, cfg=plan.cfg,
            sampler=plan.sampler, scheduler=plan.scheduler, ckpt_name=plan.ckpt_name,
            clip_skip=getattr(plan, "clip_skip", 2),
            use_face_detailer=params.face_detailer, use_hand_detailer=params.hand_detailer,
            use_freeu=use_freeu, use_upscale=params.upscale,
            ref_image_name=eff_ref_name, ref_weight=ref_weight, ref_mode=ref_mode,
            loras=loras, controlnets=controlnets or None,
            regional_prompts=regional_prompts, detailer_positive_prompt=detailer_pos,
        )

    current_seed = _workflow_seed(workflow)
    if params.seed is not None:
        _apply_seed_override_to_workflow(workflow, params.seed)
        current_seed = params.seed
    elif params.reuse_seed and code_key in existing_manifest_seeds:
        reused = existing_manifest_seeds[code_key]
        _apply_seed_override_to_workflow(workflow, reused)
        current_seed = reused
    regen_round = resolve_regen_round(code_key, existing_regen_rounds or {}, existing_qc_failed or set(), params)
    if regen_round > 0 and params.seed is None and isinstance(current_seed, int):  # 명시 --seed는 존중
        is_reused, prev_round = params.reuse_seed and code_key in existing_manifest_seeds, (existing_regen_rounds or {}).get(code_key, 0)
        current_seed = apply_regen_round(current_seed, regen_round, prev_round, reused=is_reused)
        _apply_seed_override_to_workflow(workflow, current_seed)
    target = GenerationTarget(
        code=code, section=pose.section, label=pose.label,
        assembled_prompt=pos_prompt, is_nude=is_nude,
        output_filename=out_path.name, seed=current_seed,
        character_prefix=char.prefix, character_name=char.name, regen_round=regen_round,
        controlnets=[cn.to_manifest() for cn in controlnets] or None,
    )
    track_info = f" [IP-A: {ref_mode}]" if (params.engine == "sdxl" and eff_ref_name) else ""
    track_info += controlnet.describe(controlnets)
    item = PoseWorkItem(
        code=code, pose=pose, out_path=out_path, legacy_path=legacy_path,
        sub_out_dir=sub_out_dir, sub_origin_dir=sub_origin_dir,
        legacy_sub_origin=legacy_sub_origin, is_nude=is_nude,
        workflow=workflow, target=target,
        header_line=f"  [{idx:02d}/{total_char_codes:02d}] #{code} {pose.label:<10} ({pose.section}){track_info} -> {out_path.name}",
        expected_girls=expected_girls, char_hair_descs=_multi_char_hair_descs(char, plan, expected_girls),
        pair_regions=pair.regions if is_anima and pair else (),
    )
    if not quiet:
        announce_pose_work_item(item)
    return item
