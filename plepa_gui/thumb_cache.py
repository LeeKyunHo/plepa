"""
plepa_gui.thumb_cache
갤러리 매트릭스·그리드용 경량 280px WebP 썸네일 생성·디스크 캐시 엔드포인트(`/api/thumb`).
"""

from __future__ import annotations

import asyncio
import hashlib
import os
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import FileResponse
from PIL import Image

from plepa_engine.config import PROJECTS_DIR, ROOT_DIR
from plepa_gui.api_security import (
    require_optional_api_auth as _require_optional_api_auth,
    resolve_safe_project_file,
)

THUMB_CACHE_DIR = ROOT_DIR / "temp" / "thumb_cache"
_THUMB_SEMAPHORE = asyncio.Semaphore(4)
_CACHE_HEADERS = {"Cache-Control": "public, max-age=31536000, immutable"}

thumb_router = APIRouter(
    tags=["Gallery Thumbnails"],
    dependencies=[Depends(_require_optional_api_auth)],
)


def _compute_thumb_cache_path(rel_path: str, width: int, mtime_ns: int, size_bytes: int) -> Path:
    digest = hashlib.sha1(rel_path.encode("utf-8")).hexdigest()[:20]
    return THUMB_CACHE_DIR / f"{digest}_{width}_{mtime_ns}_{size_bytes}.webp"


def _build_thumbnail_sync(src_path: Path, cache_path: Path, width: int) -> Path:
    """Pillow BILINEAR 리샘플링으로 경량 WebP 썸네일을 원자적으로 생성합니다."""
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    if cache_path.is_file():
        return cache_path
    tmp_path = cache_path.with_name(f".{cache_path.name}.{os.getpid()}.tmp")
    try:
        with Image.open(src_path) as im:
            rgb = im.convert("RGBA" if im.mode in ("RGBA", "LA") else "RGB")
            orig_w, orig_h = rgb.size
            if orig_w > width > 0:
                target_h = max(1, int(round(orig_h * (width / float(orig_w)))))
                resized = rgb.resize((width, target_h), Image.Resampling.BILINEAR)
            else:
                resized = rgb
            resized.save(tmp_path, "WEBP", quality=82, method=4)
        os.replace(tmp_path, cache_path)
    except Exception:
        if tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise
    return cache_path


async def get_or_create_thumbnail(rel_path: str, width: int = 280) -> Path:
    """안전한 프로젝트 상대 경로를 검증해 썸네일 캐시 파일 경로를 반환합니다."""
    clean_rel = (rel_path or "").strip().lstrip("/")
    src_path = resolve_safe_project_file(clean_rel, projects_dir=PROJECTS_DIR)
    if not src_path.is_file():
        raise HTTPException(status_code=404, detail=f"이미지를 찾을 수 없습니다: {clean_rel}")
    stat = src_path.stat()
    cache_path = _compute_thumb_cache_path(clean_rel, width, stat.st_mtime_ns, stat.st_size)
    if cache_path.is_file():
        return cache_path
    async with _THUMB_SEMAPHORE:
        if cache_path.is_file():
            return cache_path
        return await asyncio.to_thread(_build_thumbnail_sync, src_path, cache_path, width)


@thumb_router.get("/api/thumb")
async def api_get_thumbnail(
    rel: str = Query(..., min_length=1, description="projects/ 기준 상대 이미지 경로"),
    w: int = Query(280, ge=64, le=800, description="썸네일 가로 폭(px)"),
    v: Optional[str] = Query(None, description="mtime 기반 브라우저 캐시 버스터"),
):
    """폭 280px WebP 썸네일을 디스크 캐시에서 비동기 서빙합니다."""
    _ = v
    thumb_path = await get_or_create_thumbnail(rel, width=w)
    return FileResponse(path=thumb_path, media_type="image/webp", headers=_CACHE_HEADERS)
