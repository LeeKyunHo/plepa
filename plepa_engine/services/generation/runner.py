"""
plepa_engine.services.generation.runner
단건 에셋 분기 처리기: 기존/사본 보존, dry-run, mock 및 ComfyUI 실행 라우팅.
"""

from __future__ import annotations

import shutil
import time
from typing import Any, Callable, Optional, Set

from plepa_engine.models import CharacterConfig, GenerationResult
from plepa_engine.services.generation.plan import BatchPlan, generate_mock_image
from plepa_engine.services.generation.prefetch import cancel_unconsumed
from plepa_engine.services.generation.prefetch import should_overwrite
from plepa_engine.services.generation.prepare import PoseWorkItem
from plepa_engine.services.generation.qc_runner import (
    execute_comfy_with_qc,
    recheck_preserved_item,
)


def handle_existing_or_legacy_item(
    *,
    item: PoseWorkItem,
    existing_manifest_qc_failed: set[str],
    params: Any,
    quiet: bool,
) -> Optional[GenerationResult]:
    """기존 파일 스킵 또는 레거시 사본 복제 조건을 검사하고, 해당 시 결과를 반환합니다."""
    code_key = str(item.code).strip()
    is_prev_qc_failed = params.retry_qc_failed and (code_key in existing_manifest_qc_failed)
    overwrite = should_overwrite(params, item.out_path)

    if not overwrite and not is_prev_qc_failed and item.out_path.exists() and item.out_path.stat().st_size > 0:
        if not quiet:
            print(" [기존 파일 보존: 건너뜀]")
        return GenerationResult(target=item.target, success=True, image_path=item.out_path, duration_sec=0.0, skipped=True)

    if is_prev_qc_failed and not quiet and item.out_path.exists():
        print(" [이전 QC 불량 이력 감지 -> 자동 재생성]", end="")

    if not overwrite and not is_prev_qc_failed and not item.out_path.exists() and item.legacy_path.exists() and item.legacy_path.stat().st_size > 0:
        try:
            item.out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item.legacy_path, item.out_path)
            if not quiet:
                print(" [기존 원본에서 하이브리드 사본 복제 완료]")
            return GenerationResult(target=item.target, success=True, image_path=item.out_path, duration_sec=0.0, skipped=True)
        except Exception as cpe:
            if not quiet:
                print(f" [사본 복제 실패({cpe}) -> 신규 생성 진행]", end="")
    return None


def dispatch_pose_work_item(
    *,
    item: PoseWorkItem,
    char: CharacterConfig,
    plan: BatchPlan,
    existing_manifest_qc_failed: set[str],
    params: Any,
    validate_fn: Callable[..., Any],
    quiet: bool,
    unchecked_codes: Optional[Set[str]] = None,
) -> GenerationResult:
    """단건 포즈 작업을 기존보존 / dry_run / mock / ComfyUI 경로로 분기 실행합니다."""
    if item.prefetched_prompt_id and (params.dry_run or params.mock):
        cancel_unconsumed(plan.client, [item])

    preserved = handle_existing_or_legacy_item(
        item=item, existing_manifest_qc_failed=existing_manifest_qc_failed, params=params, quiet=quiet,
    )
    if preserved is not None:
        cancel_unconsumed(plan.client, [item])
        can_recheck = params.auto_qc and not params.dry_run and not params.mock
        if can_recheck and str(item.code).strip() in (unchecked_codes or set()):
            return recheck_preserved_item(item=item, char=char, params=params, validate_fn=validate_fn, quiet=quiet)
        return preserved

    if params.dry_run:
        if not quiet:
            print(" [DRY-RUN 완료]")
        return GenerationResult(target=item.target, success=True, image_path=item.out_path, duration_sec=0.0)

    if params.mock:
        item_start = time.time()
        generate_mock_image(item.out_path)
        duration = time.time() - item_start
        if not quiet:
            print(f" [MOCK 생성 완료: {duration:.3f}초]")
        return GenerationResult(target=item.target, success=True, image_path=item.out_path, duration_sec=duration)

    result = execute_comfy_with_qc(
        client=plan.client, item=item, char=char, params=params, validate_fn=validate_fn, quiet=quiet,
    )
    if result.success:
        # 새로 그린 그림에는 손질 전 원본이 없습니다. 옛 백업이 남으면 "원본 복원"이 다른 그림을 불러옵니다.
        for folder in (item.sub_origin_dir, item.sub_origin_dir.parent):
            (folder / item.out_path.name).unlink(missing_ok=True)
    return result
