"""
plepa_engine.services.generation.prefetch
ComfyUI 대기열 선제출(Prefetch) 헬퍼: 현재 항목의 다운로드·Auto-QC 동안 다음 항목이 GPU에서 생성되도록
캐릭터 단위 포즈 작업을 1건 앞서 큐에 등록합니다.
"""

from __future__ import annotations

import logging
from typing import Any, Callable, Iterator, List, Optional, Tuple

from plepa_engine.services.generation.prepare import PoseWorkItem, announce_pose_work_item

logger = logging.getLogger(__name__)

BuildItemFn = Callable[[int, str, bool], PoseWorkItem]


def should_overwrite(params: Any, out_path: Any) -> bool:
    """덮어쓰기 여부. overwrite_since가 있으면(이어 하기) 그 뒤에 이미 새로 만든 파일은 다시 만들지 않습니다."""
    if not params.overwrite:
        return False
    since = getattr(params, "overwrite_since", None)
    return since is None or not out_path.exists() or out_path.stat().st_mtime < since


def will_reach_comfy(item: PoseWorkItem, existing_manifest_qc_failed: set[str], params: Any) -> bool:
    """handle_existing_or_legacy_item()이 기존 파일 보존/레거시 복제로 단락하지 않는 항목인지 판별합니다 (부작용 없음)."""
    if params.dry_run or params.mock or getattr(params, "censor_only", False):
        return False
    if should_overwrite(params, item.out_path):
        return True
    if params.retry_qc_failed and str(item.code).strip() in existing_manifest_qc_failed:
        return True
    if item.out_path.exists() and item.out_path.stat().st_size > 0:
        return False
    if item.legacy_path.exists() and item.legacy_path.stat().st_size > 0:
        return False
    return True


def client_supports_prefetch(client: Any) -> bool:
    """실제 ComfyClient 공유 세션에서만 True (Mock/MagicMock 클라이언트는 자동 비활성)."""
    probe = getattr(client, "can_prefetch", None)
    if not callable(probe):
        return False
    try:
        return probe() is True
    except Exception:
        return False


def _ensure_submitted(client: Any, item: PoseWorkItem) -> None:
    if item.prefetched_prompt_id:
        return
    try:
        item.prefetched_prompt_id = client.submit_prefetch(item.workflow)
    except Exception as e:  # 선제출 실패 시 기존 동기 경로(generate_image 내부 제출)로 자연 폴백
        logger.debug(f"[Prefetch] #{item.code} 선제출 실패 -> 동기 제출 폴백: {e}")
        item.prefetched_prompt_id = None


def cancel_unconsumed(client: Any, items: List[Optional[PoseWorkItem]]) -> None:
    """아직 결과 대기에 사용되지 않은 선제출 prompt를 ComfyUI 대기열에서 제거합니다."""
    pending = [it for it in items if it is not None and it.prefetched_prompt_id]
    if not pending:
        return
    try:
        client.cancel_prompts([it.prefetched_prompt_id for it in pending])
    except Exception as e:
        logger.debug(f"[Prefetch] 대기열 제거 실패: {e}")
    for it in pending:
        it.prefetched_prompt_id = None


def iter_pose_work_items(
    *,
    char_codes: List[str],
    build_item: BuildItemFn,
    client: Any,
    enabled: bool,
    existing_manifest_qc_failed: set[str],
    params: Any,
    quiet: bool,
) -> Iterator[Tuple[int, PoseWorkItem]]:
    """(idx, item)을 순서대로 산출하며, 활성 시 현재·다음 항목을 미리 ComfyUI 대기열에 등록합니다.

    contextlib.closing()으로 감싸 소비 측이 중단(취소)하면 소비되지 않은 선제출분을 대기열에서 제거합니다.
    """
    use_prefetch = enabled and client_supports_prefetch(client)
    lookahead: Optional[PoseWorkItem] = None
    current: Optional[PoseWorkItem] = None
    total = len(char_codes)
    try:
        for idx, code in enumerate(char_codes, 1):
            if lookahead is not None:
                current, lookahead = lookahead, None
                if not quiet:
                    announce_pose_work_item(current)
            else:
                current = build_item(idx, code, quiet)

            if use_prefetch:
                if will_reach_comfy(current, existing_manifest_qc_failed, params):
                    _ensure_submitted(client, current)
                if idx < total:
                    lookahead = build_item(idx + 1, char_codes[idx], True)
                    if will_reach_comfy(lookahead, existing_manifest_qc_failed, params):
                        _ensure_submitted(client, lookahead)
            yield idx, current
    finally:
        if use_prefetch:
            cancel_unconsumed(client, [current, lookahead])
