"""
plepa_engine.services.generation.outfit_refs
의상별 레퍼런스(references/{prefix}_{의상}.webp)를 포즈의 의상에 맞춰 고르고 업로드합니다.

캐릭터 공용 레퍼런스({prefix}.webp)는 옷이 다른 포즈에 쓰면 원래 옷이 섞이므로 얼굴 보정에만 씁니다.
의상별 레퍼런스는 옷이 포즈와 같으므로 그림 전체에 적용합니다. 해당 파일이 없으면 기존 동작 그대로입니다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from plepa_engine.config import PROJECTS_DIR
from plepa_engine.prompt_builder import resolve_pose_outfit_slot

REFERENCE_SUFFIXES = (".webp", ".png", ".jpg", ".jpeg")
_SHARED_SLOTS = ("", "default", "nude")


def outfit_reference_path(roster: str, prefix: str, slot: str, projects_dir: Optional[Path] = None) -> Optional[Path]:
    """의상별 레퍼런스 파일을 찾습니다. 공용 의상과 탈의 포즈는 대상이 아닙니다."""
    slot = (slot or "").lower().strip()
    if slot in _SHARED_SLOTS:
        return None
    ref_dir = (projects_dir or PROJECTS_DIR) / roster / "references"
    return next((p for p in (ref_dir / f"{prefix}_{slot}{ext}" for ext in REFERENCE_SUFFIXES) if p.is_file()), None)


def resolve_outfit_reference(
    char: Any, pose: Any, roster: str, plan: Any, params: Any, ref_weight: float, projects_dir: Optional[Path] = None,
) -> Optional[str]:
    """이 포즈에 쓸 의상별 레퍼런스의 업로드 이름을 돌려줍니다. 쓰지 않을 때는 None 입니다."""
    if params.no_ref or params.ref_image or ref_weight <= 0.0:
        return None
    path = outfit_reference_path(roster, char.prefix, resolve_pose_outfit_slot(pose), projects_dir)
    if path is None:
        return None
    if params.dry_run or params.mock or params.censor_only:
        return path.name
    if path not in plan.uploaded_refs:
        try:
            plan.uploaded_refs[path] = plan.client.upload_image(path)
        except Exception as exc:
            print(f"  [경고] 의상 레퍼런스 업로드 실패 ({path.name}: {exc}) - 이 의상은 레퍼런스 없이 진행")
            plan.uploaded_refs[path] = None
    return plan.uploaded_refs[path]
