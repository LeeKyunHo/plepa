"""
plepa_engine.services.config_service
플에파 전역 설정 로드, 수정, 원자적 저장 및 런타임 갱신 서비스.
"""

from __future__ import annotations

import json
from typing import Any, Dict

from plepa_engine.config import (
    COMFY_HOST,
    DEFAULT_ANIMA_CFG,
    DEFAULT_ANIMA_CKPT,
    DEFAULT_ANIMA_HEIGHT,
    DEFAULT_ANIMA_SAMPLER,
    DEFAULT_ANIMA_SCHEDULER,
    DEFAULT_ANIMA_STEPS,
    DEFAULT_ANIMA_WIDTH,
    DEFAULT_ROSTER,
    ROOT_DIR,
)
from plepa_engine.services.repository import Repository, default_repo

CONFIG_FILE = ROOT_DIR / ".plepa_state" / "config.json"

DEFAULT_CONFIG: Dict[str, Any] = {
    "comfy_host": COMFY_HOST,
    "default_roster": DEFAULT_ROSTER,
    # 애니마 설정
    "anima_ckpt": DEFAULT_ANIMA_CKPT,
    "anima_steps": DEFAULT_ANIMA_STEPS,
    "anima_cfg": DEFAULT_ANIMA_CFG,
    "anima_sampler": DEFAULT_ANIMA_SAMPLER,
    "anima_scheduler": DEFAULT_ANIMA_SCHEDULER,
    "anima_width": DEFAULT_ANIMA_WIDTH,
    "anima_height": DEFAULT_ANIMA_HEIGHT,
    # 업스케일러
    "upscaler": "4x-UltraSharp.pth",
    # 자동 남성기 검열 기본값 (CPU 기본 실행)
    "censor_style": "white_silhouette",
    "censor_targets": "penis",
    "strict_censor_qc": False,
}

# 이 폴더가 더는 쓰지 않는 옛 SDXL 설정. 저장 파일에 남아 있으면 읽을 때 버립니다.
_OLD_KEYS = frozenset({"default_engine"})
_OLD_PREFIXES = ("sdxl_",)


def _drop_old(conf: Dict[str, Any]) -> Dict[str, Any]:
    return {k: v for k, v in conf.items() if k not in _OLD_KEYS and not k.startswith(_OLD_PREFIXES)}


class ConfigService:
    """설정 저장소 관리자."""

    def __init__(self, repo: Repository = default_repo):
        self.repo = repo
        self._ensure_config_exists()

    def _ensure_config_exists(self) -> None:
        """설정 파일이 없으면 기본값으로 초기 생성."""
        if not CONFIG_FILE.exists():
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            self.repo.write_json(CONFIG_FILE, DEFAULT_CONFIG)

    def get_config(self) -> Dict[str, Any]:
        """현재 저장된 설정 딕셔너리를 반환합니다."""
        try:
            saved = self.repo.read_json(CONFIG_FILE)
            merged = dict(DEFAULT_CONFIG)
            merged.update(_drop_old(saved))
            return merged
        except Exception:
            return dict(DEFAULT_CONFIG)

    def save_config(self, new_config: Dict[str, Any]) -> Dict[str, Any]:
        """설정을 업데이트하고 원자적으로 저장합니다."""
        CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
        current = self.get_config()
        current.update(_drop_old(new_config))
        self.repo.write_json(CONFIG_FILE, current)
        self._apply_runtime(current)
        return current

    def _apply_runtime(self, conf: Dict[str, Any]) -> None:
        """config.py의 전역 런타임 변수에 즉시 반영."""
        import plepa_engine.config as cfg
        if "comfy_host" in conf:
            cfg.COMFY_HOST = conf["comfy_host"]
            cfg.COMFY_URL = f"http://{conf['comfy_host']}"
            cfg.COMFY_WS_URL = f"ws://{conf['comfy_host']}/ws"
        if "default_roster" in conf:
            cfg.DEFAULT_ROSTER = conf["default_roster"]


default_config_service = ConfigService()
# 모듈 로드 시 런타임 적용
default_config_service._apply_runtime(default_config_service.get_config())
