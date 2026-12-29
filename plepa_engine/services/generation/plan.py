"""
plepa_engine.services.generation.plan
배치 생성 파라미터/해상도/결정론적 시드/Mock 유틸리티 및 실행 계획(BatchPlan) 준비 헬퍼.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from plepa_engine import anima, anima_pairs
from plepa_engine.anima_solo import GENERAL_SECTION
from plepa_engine.checkpoint_service import CheckpointService
from plepa_engine.config import COMFY_HOST, DEFAULT_SDXL_CKPT, resolve_default_mode
from plepa_engine.models import CharacterConfig, PoseEntry
from plepa_engine.multi_character import is_multi_char_pose
from plepa_engine.pipeline.pack_rules import pack_size
from plepa_engine.services.config_service import default_config_service
from plepa_engine.services.project_generation import effective_generation_config


@dataclass
class BatchPlan:
    ckpt_name: str
    width: int
    height: int
    steps: int
    cfg: float
    sampler: str
    scheduler: str
    db: Dict[str, PoseEntry]
    target_chars: List[Tuple[CharacterConfig, str]]
    char_pose_map: Dict[str, List[str]]
    total_items: int
    client: Any
    controlnet: Any = None  # plepa_engine.controlnet.ControlNetSession (run_batch에서 연결)
    uploaded_refs: Dict[Any, Optional[str]] = field(default_factory=dict)  # 이번 배치에서 올린 의상별 레퍼런스
    clip_skip: int = 2  # 체크포인트 프로필의 CLIP skip (워크플로우에 그대로 전달)
    co_char: Optional[CharacterConfig] = None  # 다인 포즈 페어링(--co-char)용 2번째 캐릭터
    co_chars: List[CharacterConfig] = field(default_factory=list)  # 애니마 2~3인 포즈에 함께 나올 캐릭터(최대 2명)
    artist_tags: str = ""  # 작품 설정의 작가 태그 켬/끔("on"/"off", 빈 값은 기본 동작)


def is_portrait_emotion_pose(pose_obj: Any) -> bool:
    """세로형 비율 포즈(000~024 또는 emotions/genit_emotions 섹션)인지 판별합니다."""
    if pose_obj is None:
        return True
    code_s = str(getattr(pose_obj, "code", "") or "").strip()
    if code_s.isdigit():
        return 0 <= int(code_s) <= 24
    return str(getattr(pose_obj, "section", "") or "").strip().lower() in ("emotions", "genit_emotions")


def get_optimal_resolution_for_pose(
    pose_obj: Any,
    default_w: int,
    default_h: int,
    engine: str = "sdxl",
    user_specified: bool = False,
) -> Tuple[int, int]:
    """포즈 대역별 하이브리드 최적 해상도(000~024 세로 832x1216 / 025+ 가로 1216x832)를 반환합니다."""
    del engine
    pair_wh = anima_pairs.pair_size(pose_obj)
    if pair_wh is not None:
        return pair_wh
    if user_specified:
        return default_w, default_h
    pack_wh = pack_size(pose_obj, default_w, default_h)
    if pack_wh is not None:
        return pack_wh
    short_side, long_side = min(default_w, default_h), max(default_w, default_h)
    portrait = is_portrait_emotion_pose(pose_obj) or getattr(pose_obj, "section", "") == GENERAL_SECTION
    return (short_side, long_side) if portrait else (long_side, short_side)


def generate_mock_image(output_path: Path) -> None:
    """ComfyUI 연동 없이 0.001초 만에 더미 WebP 이미지를 생성하여 파이프라인 무결성을 검증합니다."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    try:
        from PIL import Image
        img = Image.new("RGB", (64, 64), color=(60, 100, 180))
        img.save(output_path, "WEBP", quality=80)
    except Exception:
        tiny_webp = b"RIFF\x1a\x00\x00\x00WEBPVP8L\x0e\x00\x00\x00/x\x00\x00\x00\x00\x00\x88\x88\xfe\x07\x00\x00"
        with open(output_path, "wb") as f:
            f.write(tiny_webp)


def compute_deterministic_pose_seed(pose_code: str, char_prefix: str) -> int:
    """포즈 코드 및 캐릭터 식별자 기반의 프로세스 독립적 결정론적 시드를 산출합니다."""
    code_digits = re.sub(r"\D", "", str(pose_code or "").strip())
    numeric_code = int(code_digits) if code_digits else (zlib.crc32(str(pose_code or "").encode("utf-8")) % 1000)
    char_offset = zlib.crc32(str(char_prefix or "").encode("utf-8")) % 100000
    return numeric_code * 1000 + char_offset


def resolve_effective_sdxl_params(
    params: Any,
    conf: Dict[str, Any],
    profile: Any,
) -> Tuple[int, int, int, float, str, str]:
    """실효 SDXL 생성 파라미터 산출 우선순위: params.* > conf['sdxl_*'] > profile.*.

    conf는 작품 설정(projects/<작품>/generation.json)이 덮인 실효 설정입니다.
    """
    saved_ckpt = str(conf.get("sdxl_ckpt") or "").strip()
    explicit_ckpt = str(params.ckpt or "").strip()
    use_saved_conf = (not explicit_ckpt) or (explicit_ckpt == saved_ckpt)

    def _pick(param_val: Any, conf_key: str, prof_val: Any, caster: Any) -> Any:
        if param_val is not None and (caster is not str or str(param_val).strip()):
            return caster(str(param_val).strip() if caster is str else param_val)
        if use_saved_conf and conf.get(conf_key):
            return caster(str(conf[conf_key]).strip() if caster is str else conf[conf_key])
        return caster(prof_val)

    return (
        _pick(params.width, "sdxl_width", profile.width, int),
        _pick(params.height, "sdxl_height", profile.height, int),
        _pick(params.steps, "sdxl_steps", profile.steps, int),
        _pick(params.cfg, "sdxl_cfg", profile.cfg, float),
        _pick(params.sampler, "sdxl_sampler", profile.sampler, str),
        _pick(params.scheduler, "sdxl_scheduler", profile.scheduler, str),
    )


def normalize_engine_params(params: Any, char_svc: Any, quiet: bool) -> None:
    """단일 캐릭터 default_mode 및 레거시 엔진 지정값을 SDXL 단일 파이프라인으로 정규화합니다."""
    if anima.is_anima(params.engine):
        # 캐릭터 JSON의 default_mode("sdxl")는 옛 FLUX와 구분하던 값이라 애니마 실행을 바꾸지 않습니다.
        params.engine = anima.ENGINE
        return
    target_chars_prelim = char_svc.resolve_characters(params.character_expr, roster=params.roster)
    if len(target_chars_prelim) == 1:
        char_obj, _ = target_chars_prelim[0]
        if hasattr(char_obj, "default_mode") and char_obj.default_mode:
            try:
                resolved_engine = resolve_default_mode(char_obj.default_mode)
                if resolved_engine != "sdxl":
                    if not quiet:
                        print(f"  [안내] 캐릭터 '{char_obj.prefix}'의 레거시 default_mode '{char_obj.default_mode}'는 SDXL 단일화 원칙에 따라 'sdxl'로 실행됩니다.")
                    resolved_engine = "sdxl"
                params.engine = resolved_engine
            except ValueError as ve:
                if not quiet:
                    print(f"  [경고] 캐릭터 default_mode '{char_obj.default_mode}' 무효: {ve}")

    if params.engine != "sdxl":
        if not quiet:
            print(f"  [안내] 레거시 엔진 '{params.engine}' 요청은 SDXL 단일 파이프라인으로 자동 정규화됩니다.")
        params.engine = "sdxl"


def _print_batch_banner(plan: BatchPlan, params: Any) -> None:
    print("=" * 60)
    is_anima = anima.is_anima(params.engine)
    print(f"  [플에파] {'애니마' if is_anima else 'SDXL'} 파이프라인 가동 모드: {plan.ckpt_name}")
    print(f"  대상 캐릭터: 총 {len(plan.target_chars)}명 ({', '.join(c.prefix for c, _ in plan.target_chars)})")
    print("  젠더별 포즈 필터링:")
    for char, _ in plan.target_chars:
        pose_count = len(plan.char_pose_map[char.prefix])
        gender_label = "오토코노코(150~209)" if char.gender == "otokonoko" else f"{char.gender}(V3 표준)"
        print(f"    - {char.name} ({char.prefix}): {pose_count}개 [{gender_label}]")
    print(f"  총 생성 에셋: {plan.total_items}개")
    print(f"  해상도: {plan.width}x{plan.height} | 스텝: {plan.steps} | CFG: {plan.cfg} | 샘플러: {plan.sampler} / {plan.scheduler}")
    if params.profile:
        print(f"  프로필: '{params.profile}' 적용")
    if params.bg:
        print(f"  즉석 배경: '{params.bg}'")
    if params.custom_neg:
        print(f"  추가 네거티브: '{params.custom_neg}'")
    if params.mock:
        print("  시뮬레이션: --mock 모드 활성화 (초고속 더미 생성)")
    print(f"  작업 모드: {'강제 덮어쓰기 (--overwrite / -f)' if params.overwrite else '빈칸 채우기 (기본: 기존 파일 보존)'}")
    print(f"  파일명 형식: {params.naming}")
    if is_anima:
        for notice in anima.unsupported_notices(params):
            print(f"  [안내] {notice}")
    fd_active = not is_anima and (True if params.face_detailer is None else params.face_detailer)
    print(f"  보정 옵션: Face Detailer={'활성' if fd_active else '비활성'}, Hand Detailer={'활성' if params.hand_detailer and not is_anima else '비활성'}, Upscale={'활성' if params.upscale else '비활성'}")
    if params.censor:
        print(f"  자동 검열: 활성 (스타일: {params.censor_style}, 대상: {params.censor_targets}, 앵커폴백: {params.anchor_fallback})")
    print("=" * 60)


def prepare_batch_plan(
    *,
    params: Any,
    char_svc: Any,
    pose_svc: Any,
    resolve_params_fn: Callable[..., Tuple[int, int, int, float, str, str]],
    comfy_client_cls: Any,
    quiet: bool,
) -> BatchPlan:
    """설정/체크포인트/캐릭터/포즈 해석과 ComfyUI 사전 연결 검사를 수행합니다."""
    normalize_engine_params(params, char_svc, quiet)

    conf = effective_generation_config(default_config_service.get_config(), params.roster)
    is_anima = anima.is_anima(params.engine)
    ckpt_name = anima.resolve_checkpoint(params, conf) if is_anima else (params.ckpt or conf.get("sdxl_ckpt", DEFAULT_SDXL_CKPT))
    profile = None if is_anima else CheckpointService().get_profile_for_checkpoint(ckpt_name)
    width, height, steps, cfg, sampler, scheduler = (
        anima.resolve_params(params, conf) if is_anima else resolve_params_fn(params, conf, profile)
    )
    if not quiet and params.ckpt and profile is not None:
        print(f"  체크포인트 프로필: '{profile.name}' 자동 적용")

    db = pose_svc.load_pose_db(engine="anima" if is_anima else "sdxl", roster=params.roster)
    target_chars = char_svc.resolve_characters(params.character_expr, roster=params.roster)
    unstable_kw = {"include_unstable": True} if getattr(params, "include_unstable", False) else {}
    codes = pose_svc.resolve_pose_codes(params.pose_expr, db, roster=params.roster, **unstable_kw)
    if params.profile:
        target_chars = [(c.with_profile(params.profile), r) for c, r in target_chars]

    comfy_host = conf.get("comfy_host", COMFY_HOST)
    client = comfy_client_cls(host=comfy_host)
    if not params.dry_run and not params.mock and not params.censor_only and not client.check_connection():
        raise ConnectionError(
            f"ComfyUI 서버({comfy_host})에 연결할 수 없습니다. "
            "ComfyUI의 run_nvidia_gpu.bat를 가동해 주십시오."
        )

    co_char_expr = str(getattr(params, "co_char", None) or "").strip()
    co_char_obj: Optional[CharacterConfig] = None
    co_chars = anima_pairs.resolve_co_chars(co_char_expr, char_svc, params.roster) if is_anima else []
    if co_char_expr and not is_anima:
        co_resolved = char_svc.resolve_characters(co_char_expr, roster=params.roster)
        if co_resolved:
            co_char_obj = co_resolved[0][0]

    char_pose_map: Dict[str, List[str]] = {}
    for char, actual_roster in target_chars:
        allowed_codes: List[str] = []
        for c in codes:
            pose_obj = db.get(c)
            if not pose_svc.is_pose_allowed_for_character(pose_obj, char, roster=actual_roster, code=c):
                continue
            if is_anima and is_multi_char_pose(pose_obj):
                reason = "애니마용 자세 가이드가 없습니다"
                if anima_pairs.pair_meta(pose_obj):
                    cast, reason = anima_pairs.resolve_cast(char, co_chars, pose_obj)
                    if cast:
                        allowed_codes.append(c)
                        continue
                if not quiet:
                    print(f"  [안내] 다인 포즈 #{c} 스킵: {reason}.")
                continue
            if is_multi_char_pose(pose_obj) and co_char_obj is None:
                if not quiet:
                    print(f"  [안내] 다인 포즈 #{c}는 --co-char <캐릭터> 지정 시에만 생성됩니다 (스킵).")
                continue
            allowed_codes.append(c)
        char_pose_map[char.prefix] = allowed_codes
    plan = BatchPlan(
        ckpt_name=ckpt_name,
        artist_tags=str(conf.get("artist_tags") or ""),
        clip_skip=int(getattr(profile, "clip_skip", 2) or 2),
        width=width,
        height=height,
        steps=steps,
        cfg=cfg,
        sampler=sampler,
        scheduler=scheduler,
        db=db,
        target_chars=target_chars,
        char_pose_map=char_pose_map,
        total_items=sum(len(poses) for poses in char_pose_map.values()),
        client=client,
        co_char=co_char_obj,
        co_chars=co_chars,
    )
    if not quiet:
        _print_batch_banner(plan, params)
    return plan
