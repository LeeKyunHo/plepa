"""
plepa_engine.services.generation
배치 이미지 생성 준비·실행·Auto-QC·매니페스트 기록 하위 헬퍼 서브패키지.
"""

from plepa_engine.services.generation.manifest import (
    load_manifest_state,
    save_batch_manifest_atomic,
)
from plepa_engine.services.generation.plan import (
    BatchPlan,
    compute_deterministic_pose_seed,
    generate_mock_image,
    get_optimal_resolution_for_pose,
    is_portrait_emotion_pose,
    prepare_batch_plan,
)
from plepa_engine.services.generation.prepare import (
    PoseWorkItem,
    build_pose_work_item,
    resolve_char_workspace,
)
from plepa_engine.services.generation.qc_runner import (
    execute_comfy_with_qc,
    recheck_preserved_item,
)
from plepa_engine.services.generation.runner import (
    dispatch_pose_work_item,
    handle_existing_or_legacy_item,
)

__all__ = [
    "BatchPlan",
    "PoseWorkItem",
    "load_manifest_state",
    "save_batch_manifest_atomic",
    "is_portrait_emotion_pose",
    "get_optimal_resolution_for_pose",
    "generate_mock_image",
    "compute_deterministic_pose_seed",
    "prepare_batch_plan",
    "resolve_char_workspace",
    "build_pose_work_item",
    "handle_existing_or_legacy_item",
    "execute_comfy_with_qc",
    "recheck_preserved_item",
    "dispatch_pose_work_item",
]
