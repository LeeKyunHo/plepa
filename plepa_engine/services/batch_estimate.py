"""
plepa_engine.services.batch_estimate
배치를 시작하기 전에 실제 생성 장수와 예상 시간을 계산한다(생성·파일 쓰기 없음).
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Any, Dict, Iterable, List, Optional

from plepa_engine.comfy_client import ComfyClient
from plepa_engine.services.asset_label_match import current_codes
from plepa_engine.services.asset_scope import NEED_PARTNER_MESSAGE
from plepa_engine.services.asset_service import default_asset_service
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.generation.plan import prepare_batch_plan
from plepa_engine.services.generation_service import GenerationParams
from plepa_engine.services.pose_service import default_pose_service

DEFAULT_SEC_PER_IMAGE = 40.0  # 최근 생성 기록이 없을 때 쓰는 대략값(QC 재시도 제외)
_MIN_REAL_SEC = 2.0  # 이보다 빠른 항목은 건너뛰기·미리보기이므로 평균에서 뺀다


@dataclass
class BatchEstimate:
    """시작 확인 창에 보여 줄 배치 규모."""

    char_count: int
    total: int  # 캐릭터×포즈 조합(대상 아님 제외)
    existing: int  # 이미 있는 이미지
    to_make: int
    seconds: float
    overwrite: bool
    free: bool  # 미리보기·mock이라 ComfyUI 생성이 없음
    needs_partner: List[str] = field(default_factory=list)  # 상대 캐릭터가 없어 빠지는 2~3인 포즈


def average_seconds(completed_items: Iterable[Dict[str, Any]]) -> float:
    """최근 실제로 생성한 이미지의 장당 평균 시간(초). 기록이 없으면 기본값."""
    secs = [float(i.get("duration_sec") or 0.0) for i in completed_items]
    real = [s for s in secs if s >= _MIN_REAL_SEC]
    return sum(real) / len(real) if real else DEFAULT_SEC_PER_IMAGE


def format_duration(seconds: float) -> str:
    minutes = max(1, round(seconds / 60))
    if minutes < 60:
        return f"약 {minutes}분"
    hours, rest = divmod(minutes, 60)
    return f"약 {hours}시간" + (f" {rest}분" if rest else "")


def estimate_batch(params: GenerationParams, completed_items: Optional[List[Dict[str, Any]]] = None) -> BatchEstimate:
    """실제 생성과 같은 규칙으로 대상 조합을 풀어 장수를 센다. 포즈 표현식이 잘못되면 ValueError를 그대로 올린다."""
    plan = prepare_batch_plan(
        params=replace(params, dry_run=True), char_svc=default_character_service, pose_svc=default_pose_service,
        comfy_client_cls=ComfyClient, quiet=True,
    )
    existing = 0
    for char, roster in plan.target_chars:
        have = current_codes(default_asset_service.list_character_assets(char.prefix, roster))
        existing += sum(1 for code in plan.char_pose_map[char.prefix] if code in have)
    to_make = plan.total_items if params.overwrite else plan.total_items - existing
    free = bool(params.dry_run or params.mock)
    seconds = 0.0 if free else to_make * average_seconds(completed_items or [])
    return BatchEstimate(
        char_count=sum(1 for codes in plan.char_pose_map.values() if codes),
        total=plan.total_items, existing=existing, to_make=to_make, seconds=seconds,
        overwrite=bool(params.overwrite), free=free, needs_partner=plan.needs_partner,
    )


def partner_notice(codes: List[str]) -> str:
    """상대 캐릭터를 적지 않아 빠지는 포즈를 알리는 문구."""
    return f"{NEED_PARTNER_MESSAGE}: {', '.join(codes)}은(는) 상대가 있어야 합니다. '다인 포즈 페어 캐릭터' 칸에 적으세요."


def estimate_lines(est: BatchEstimate) -> List[str]:
    """확인 창 문구."""
    lines = [f"캐릭터 {est.char_count}명 · 대상 {est.total}장"]
    if est.needs_partner:
        lines.append(partner_notice(est.needs_partner))
    if est.overwrite:
        lines.append(f"이미 있는 {est.existing}장도 새로 만들어 덮어씁니다.")
    elif est.existing:
        lines.append(f"이미 있는 {est.existing}장은 건너뜁니다.")
    if est.free:
        lines.append("새 이미지를 생성하지 않는 작업입니다.")
    else:
        lines.append(f"새로 만들 이미지 {est.to_make}장 · {format_duration(est.seconds)} (불량 재시도가 있으면 더 걸립니다)")
    return lines
