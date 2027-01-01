"""
plepa_engine.services.generation.plan
배치 생성 파라미터/해상도/결정론적 시드/Mock 유틸리티 및 실행 계획(BatchPlan) 준비 헬퍼.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Tuple

from plepa_engine import anima, anima_pairs, anima_worlds
from plepa_engine.config import COMFY_HOST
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
    co_chars: List[CharacterConfig] = field(default_factory=list)  # 2~3인 포즈에 함께 나올 캐릭터(최대 2명)
    needs_partner: List[str] = field(default_factory=list)  # 상대 캐릭터를 적지 않아 건너뛴 2~3인 포즈 코드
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
    user_specified: bool = False,
) -> Tuple[int, int]:
    """포즈 대역별 하이브리드 최적 해상도(000~024 세로 832x1216 / 025+ 가로 1216x832)를 반환합니다."""
    pair_wh = anima_pairs.pair_size(pose_obj)
    if pair_wh is not None:
        return pair_wh
    if user_specified:
        return default_w, default_h
    pack_wh = pack_size(pose_obj, default_w, default_h)
    if pack_wh is not None:
        return pack_wh
    short_side, long_side = min(default_w, default_h), max(default_w, default_h)
    portrait = is_portrait_emotion_pose(pose_obj) or anima_worlds.is_portrait(pose_obj)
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


def _print_batch_banner(plan: BatchPlan, params: Any) -> None:
    print("=" * 60)
    print(f"  [플에파] 애니마 모델: {plan.ckpt_name}")
    print(f"  대상 캐릭터: 총 {len(plan.target_chars)}명 ({', '.join(c.prefix for c, _ in plan.target_chars)})")
    print("  젠더별 포즈 필터링:")
    for char, _ in plan.target_chars:
        pose_count = len(plan.char_pose_map[char.prefix])
        gender_label = "오토코노코" if char.gender == "otokonoko" else char.gender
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
    print(f"  업스케일: {'활성' if params.upscale else '비활성'}")
    print("=" * 60)


def prepare_batch_plan(
    *,
    params: Any,
    char_svc: Any,
    pose_svc: Any,
    comfy_client_cls: Any,
    quiet: bool,
) -> BatchPlan:
    """설정/체크포인트/캐릭터/포즈 해석과 ComfyUI 사전 연결 검사를 수행합니다."""
    conf = effective_generation_config(default_config_service.get_config(), params.roster)
    ckpt_name = anima.resolve_checkpoint(params, conf)
    width, height, steps, cfg, sampler, scheduler = anima.resolve_params(params, conf)

    db = pose_svc.load_pose_db(engine=anima.ENGINE, roster=params.roster)
    target_chars = char_svc.resolve_characters(params.character_expr, roster=params.roster)
    unstable_kw = {"include_unstable": True} if getattr(params, "include_unstable", False) else {}
    codes = pose_svc.resolve_pose_codes(params.pose_expr, db, roster=params.roster, **unstable_kw)
    if params.profile:
        target_chars = [(c.with_profile(params.profile), r) for c, r in target_chars]

    comfy_host = conf.get("comfy_host", COMFY_HOST)
    client = comfy_client_cls(host=comfy_host)
    if not params.dry_run and not params.mock and not client.check_connection():
        raise ConnectionError(
            f"ComfyUI 서버({comfy_host})에 연결할 수 없습니다. "
            "ComfyUI의 run_nvidia_gpu.bat를 가동해 주십시오."
        )

    co_chars = anima_pairs.resolve_co_chars(str(params.co_char or "").strip(), char_svc, params.roster)

    char_pose_map: Dict[str, List[str]] = {}
    needs_partner: List[str] = []
    for char, actual_roster in target_chars:
        allowed_codes: List[str] = []
        for c in codes:
            pose_obj = db.get(c)
            if not pose_svc.is_pose_allowed_for_character(pose_obj, char, roster=actual_roster, code=c):
                continue
            if is_multi_char_pose(pose_obj):
                reason = "애니마용 자세 가이드가 없습니다"
                if anima_pairs.pair_meta(pose_obj):
                    cast, reason = anima_pairs.resolve_cast(char, co_chars, pose_obj)
                    if cast:
                        allowed_codes.append(c)
                        continue
                    if c not in needs_partner:
                        needs_partner.append(c)
                if not quiet:
                    print(f"  [안내] 다인 포즈 #{c} 스킵: {reason}.")
                continue
            allowed_codes.append(c)
        char_pose_map[char.prefix] = allowed_codes
    plan = BatchPlan(
        ckpt_name=ckpt_name,
        artist_tags=str(conf.get("artist_tags") or ""),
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
        co_chars=co_chars,
        needs_partner=needs_partner,
    )
    if not quiet:
        _print_batch_banner(plan, params)
    return plan
