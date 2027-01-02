"""
plepa_gui.api_file_ops
원자적 이미지 교체, 직접 고친 그림 저장 및 백그라운드 리롤 큐 등록 비즈니스 로직.
"""

from __future__ import annotations

import base64
import io
import os
import shutil
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, Optional

from fastapi import HTTPException
from PIL import Image

from plepa_engine.config import DEFAULT_ROSTER
from plepa_engine.services.asset_scope import is_archived, pair_reroll_cast
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.generation_service import GenerationParams
from plepa_gui.api_schemas import (
    FillMissingRequest,
    ReapplyCensorAssetRequest,
    RerollRequest,
    RetouchAssetRequest,
)
from plepa_gui.api_security import extract_pose_code_from_name


def atomic_copy_file(src: Path, dst: Path) -> None:
    """임시 파일 경유 os.replace로 원본 파일을 원자적으로 복사합니다."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.stem}_", suffix=dst.suffix, dir=str(dst.parent))
    tmp_path = Path(tmp_name)
    try:
        os.close(fd)
        shutil.copy2(str(src), str(tmp_path))
        os.replace(str(tmp_path), str(dst))
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def atomic_save_webp(img: Image.Image, dst: Path) -> None:
    """PIL 이미지를 임시 WEBP 파일로 인코딩 후 원자적으로 교체합니다."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dst.stem}_", suffix=".webp", dir=str(dst.parent))
    tmp_path = Path(tmp_name)
    try:
        os.close(fd)
        img.save(str(tmp_path), "WEBP", quality=92, method=4)
        os.replace(str(tmp_path), str(dst))
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def resolve_auto_qc(conf: Dict[str, Any], auto_qc: Any) -> bool:
    """요청에 자동 검사 값이 있으면 그 값을, 없으면 전역 설정을 씁니다."""
    return bool(conf.get("auto_qc", True)) if auto_qc is None else bool(auto_qc)


def resolve_censor_opts(conf: Dict[str, Any], req: Any) -> Dict[str, Any]:
    """요청 검열 옵션이 비어 있으면 전역 설정 기본값을 상속합니다."""
    return {
        "censor": bool(getattr(req, "censor", False)),
        "censor_style": str(getattr(req, "censor_style", None) or conf.get("censor_style", "white_silhouette")),
        "censor_targets": str(getattr(req, "censor_targets", None) or conf.get("censor_targets", "penis")),
        "strict_censor_qc": (
            bool(conf.get("strict_censor_qc", False))
            if getattr(req, "strict_censor_qc", None) is None
            else bool(req.strict_censor_qc)
        ),
    }


def reroll_source_name(req: RerollRequest, safe_roster: str) -> Optional[str]:
    """다시 뽑을 원래 그림의 파일 이름. 그 캐릭터의 그림이 아니거나 보관 폴더(_legacy, *_origin)면 400으로 막습니다."""
    if not req.rel_path:
        return None
    parts = Path(req.rel_path.strip().replace("\\", "/")).parts
    if parts[:3] != (safe_roster, "assets", req.char) or len(parts) < 4 or ".." in parts or is_archived(parts[2:]):
        raise HTTPException(status_code=400, detail=f"다시 뽑을 수 없는 그림입니다: {req.rel_path}")
    return parts[-1]


def enqueue_reroll_job(req: RerollRequest, safe_roster: str, config_service: Any, job_manager: Any) -> Dict[str, Any]:
    """단일 컷 리롤 요청을 GlobalJobManager FIFO 큐에 등록하고 응답 페이로드를 반환합니다."""
    conf = config_service.get_config()
    auto_qc = resolve_auto_qc(conf, req.auto_qc)
    c_opts = resolve_censor_opts(conf, req)
    co_char, blocked = pair_reroll_cast(
        safe_roster, req.char, req.code, reroll_source_name(req, safe_roster), default_character_service
    )
    if blocked:
        raise HTTPException(status_code=400, detail=blocked)
    params = GenerationParams(
        character_expr=req.char,
        pose_expr=req.code,
        roster=safe_roster,
        overwrite=True,
        co_char=co_char,
        auto_qc=auto_qc,
        max_retries=3 if auto_qc else 0,
        reuse_seed=req.reuse_seed,
        **c_opts,
    )
    started, queue_pos = job_manager.enqueue_job(params, label=f"리롤 {req.char}:{req.code}")
    msg = (
        f"#{req.code} [{req.char}] 리롤 생성이 시작되었습니다."
        if started
        else f"#{req.code} [{req.char}] 리롤이 대기열 #{queue_pos}에 등록되었습니다."
    )
    return {
        "success": True,
        "queued": not started,
        "queue_position": queue_pos,
        "message": msg,
        "char": req.char,
        "code": req.code,
        "auto_qc": auto_qc,
        "censor_style": c_opts["censor_style"],
    }


def enqueue_fill_missing_jobs(
    req: FillMissingRequest,
    safe_roster: str,
    asset_service: Any,
    config_service: Any,
    job_manager: Any,
) -> Dict[str, Any]:
    """누락된 포즈만 선별하여 캐릭터별 작업을 GlobalJobManager FIFO 큐에 등록합니다."""
    conf = config_service.get_config()
    auto_qc = resolve_auto_qc(conf, req.auto_qc)
    c_opts = resolve_censor_opts(conf, req)
    missing_map = asset_service.get_missing_poses_by_character(safe_roster)

    target_chars = [req.char] if req.char else list(missing_map.keys())
    tasks_queued = 0
    jobs_submitted = 0

    for char_pfx in target_chars:
        codes = missing_map.get(char_pfx, [])
        if not codes:
            continue
        tasks_queued += len(codes)
        jobs_submitted += 1
        params = GenerationParams(
            character_expr=char_pfx,
            pose_expr=",".join(codes),
            roster=safe_roster,
            overwrite=False,
            auto_qc=auto_qc,
            **c_opts,
        )
        job_manager.enqueue_job(params, label=f"누락채우기 {char_pfx} ({len(codes)}종)")

    return {
        "success": True,
        "tasks_queued": tasks_queued,
        "jobs_submitted": jobs_submitted,
        "auto_qc": auto_qc,
        "censor_style": c_opts["censor_style"],
        "message": f"총 {tasks_queued}개의 누락 포즈 생성이 대기열({jobs_submitted}건)에 안전하게 등록되었습니다.",
    }


def execute_reapply_censor(
    req: ReapplyCensorAssetRequest,
    target_path: Path,
    origin_path: Path,
    projects_dir: Path,
) -> Dict[str, Any]:
    """원본(_origin)에서 CPU 자동 검열을 재실행하여 본체 WEBP 파일을 원자적으로 교체합니다."""
    from plepa_engine.censor import censor_image

    pose_code = (req.pose_code or "").strip() or extract_pose_code_from_name(target_path.name)
    targets = tuple(t.strip() for t in (req.censor_targets or "penis").split(",") if t.strip()) or ("penis",)
    roster_name = req.roster
    if not roster_name:
        try:
            roster_name = target_path.resolve().relative_to(projects_dir.resolve()).parts[0]
        except Exception:
            roster_name = DEFAULT_ROSTER

    with Image.open(origin_path) as raw_img:
        src_img = raw_img.convert("RGB")

    censored_img, det_count = censor_image(
        src_img,
        style=req.censor_style or "white_silhouette",
        targets=targets,
        min_confidence=req.min_confidence,
        pose_code=pose_code or None,
        enable_anchor_fallback=req.enable_anchor_fallback,
        roster=roster_name,
    )
    atomic_save_webp(censored_img, target_path)
    return {
        "success": True,
        "rel_path": req.rel_path,
        "censor_style": req.censor_style,
        "detected_count": int(det_count),
        "message": f"{req.censor_style} 즉시 재검열 완료 (탐지 {int(det_count)}건)",
    }


def keep_first_original(target_path: Path) -> None:
    """직접 고치기 전 그림을 {캐릭터}_origin 폴더에 한 번만 보관합니다. "원본 복원"이 이 파일을 씁니다."""
    parts = target_path.parts
    if "assets" not in parts or parts.index("assets") + 2 >= len(parts) or not target_path.is_file():
        return  # 캐릭터 폴더 밖의 그림은 원본 폴더가 없습니다
    i = parts.index("assets")
    origin = Path(*parts[: i + 1], f"{parts[i + 1]}_origin", *parts[i + 2:])
    if not origin.exists():
        atomic_copy_file(target_path, origin)


def execute_retouch_asset(req: RetouchAssetRequest, target_path: Path) -> Dict[str, Any]:
    """화면에서 고친 그림(Base64)을 디코딩하여 본체 WEBP 파일에 원자적으로 덮어씁니다."""
    raw_b64 = (req.image_base64 or "").strip()
    if not raw_b64:
        raise HTTPException(status_code=400, detail="이미지 데이터가 비어 있습니다.")
    if "," in raw_b64:
        raw_b64 = raw_b64.split(",", 1)[1]

    try:
        img_bytes = base64.b64decode(raw_b64, validate=False)
        with Image.open(io.BytesIO(img_bytes)) as opened_img:
            img = opened_img.convert("RGB")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"유효하지 않은 이미지 데이터입니다: {exc}") from exc

    keep_first_original(target_path)
    atomic_save_webp(img, target_path)
    return {
        "success": True,
        "rel_path": req.rel_path,
        "filename": target_path.name,
        "timestamp": int(time.time()),
        "message": "손질 저장 및 파일 교체 완료",
    }
