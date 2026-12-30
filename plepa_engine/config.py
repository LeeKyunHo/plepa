"""
plepa_engine.config
플에파 전용 기본 설정 및 환경 변수 처리 모듈.
"""

from __future__ import annotations

import os
from pathlib import Path

# ── 기본 경로 (상대 경로 기준 자동 산출) ──
ROOT_DIR = Path(__file__).resolve().parent.parent
PROJECTS_DIR = ROOT_DIR / "projects"
DATA_DIR = ROOT_DIR / "data"
THEMES_DIR = DATA_DIR / "themes"
DOCS_DIR = ROOT_DIR / "docs"
SCRIPTS_DIR = ROOT_DIR / "scripts"
DEFAULT_ROSTER = "default"
POSE_SETS_PATH = DATA_DIR / "pose_sets.json"
SDXL_POSE_DB_PATH = DATA_DIR / "sdxl_pose_database.json"
POSE_DB_PATH = SDXL_POSE_DB_PATH  # 시스템 번호 포즈 파일. 파일 이름은 본진과 같게 둡니다

# ── ComfyUI 통신 설정 ──
COMFY_HOST = os.environ.get("COMFYUI_HOST", "127.0.0.1:8188")
COMFY_URL = f"http://{COMFY_HOST}"
COMFY_WS_URL = f"ws://{COMFY_HOST}/ws"

# ── 애니마 엔진 기본값 (2026-12-29 모델 비교로 확정) ──
DEFAULT_ANIMA_CKPT = os.environ.get("PLEPA_ANIMA_CKPT", "NovaAnimeAL_v80_29B_Anima.safetensors")
DEFAULT_ANIMA_STEPS = 30
DEFAULT_ANIMA_CFG = 4.0
ANIMA_CFG_OFF_FROM = 22 / 30  # 이 지점부터 CFG 1(네거티브 계산 생략). 1인 12%, 2인 6% 빨라지고 그림은 같았음
DEFAULT_ANIMA_SAMPLER = "euler"
DEFAULT_ANIMA_SCHEDULER = "simple"
DEFAULT_ANIMA_WIDTH = 832
DEFAULT_ANIMA_HEIGHT = 1216
ANIMA_CLIP = "qwen_3_06b_base.safetensors"
ANIMA_VAE = "qwen_image_vae.safetensors"

# ── 웹포맷(WebP) 저장 품질 ──
WEBP_QUALITY = 95
WEBP_METHOD = 4

# ── 업스케일 모델 ──
DEFAULT_UPSCALER = os.environ.get("PLEPA_UPSCALER", "4x-UltraSharp.pth")


def configure_stdio() -> None:
    """윈도우 콘솔 환경에서 유니코드 출력(cp949 에러) 방지."""
    import sys
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if hasattr(sys.stderr, "reconfigure"):
        try:
            sys.stderr.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

