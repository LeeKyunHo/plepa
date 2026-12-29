"""
plepa_engine.services.project_generation
작품(로스터)별 생성 기본값: projects/<작품>/generation.json.

전역 설정(.plepa_state/config.json)은 프로그램 전체에 하나뿐이라, 작품마다 다른 모델을 쓰려면
작품 폴더에 이 파일을 둡니다. 파일이 없거나 키가 비어 있으면 전역 설정을 그대로 씁니다.
우선순위: 명령에 직접 준 값 > 작품 설정 > 전역 설정 > 체크포인트 프로필.
"""

from __future__ import annotations

import json
from typing import Any, Dict

from plepa_engine.config import PROJECTS_DIR

GENERATION_FILE = "generation.json"
ALLOWED_KEYS = (
    "sdxl_ckpt", "sdxl_steps", "sdxl_cfg", "sdxl_sampler", "sdxl_scheduler",
    "sdxl_width", "sdxl_height", "artist_tags",
    "anima_ckpt", "anima_steps", "anima_cfg", "anima_sampler", "anima_scheduler",
    "anima_width", "anima_height",
)
ARTIST_TAG_MODES = ("on", "off")


def load_project_generation(roster: Any) -> Dict[str, Any]:
    """작품 폴더의 generation.json에서 허용된 키만 읽어 돌려줍니다. 없거나 깨졌으면 빈 dict."""
    name = str(roster or "").strip()
    if not name:
        return {}
    path = PROJECTS_DIR / name / GENERATION_FILE
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        print(f"  [경고] 작품 생성 설정을 읽지 못했습니다: {path}")
        return {}
    if not isinstance(data, dict):
        return {}
    out = {k: data[k] for k in ALLOWED_KEYS if data.get(k) not in (None, "")}
    mode = str(out.get("artist_tags", "")).strip().lower()
    if "artist_tags" in out and mode not in ARTIST_TAG_MODES:
        out.pop("artist_tags")
    elif mode:
        out["artist_tags"] = mode
    return out


def effective_generation_config(conf: Dict[str, Any], roster: Any) -> Dict[str, Any]:
    """전역 설정 사본 위에 작품 설정을 덮어쓴 dict를 돌려줍니다 (전역 설정 자체는 바꾸지 않음)."""
    merged = dict(conf or {})
    merged.update(load_project_generation(roster))
    return merged
