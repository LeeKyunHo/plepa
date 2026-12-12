"""
plepa_engine.services.controlnet_options
ControlNet 전역 생성 옵션의 삼위일체(Trinity Sync) 메타데이터.

`generation_options.GENERATION_OPTION_SPECS`에 한 줄(`*CONTROLNET_OPTION_SPECS`)로 펼쳐 넣는다.
본진 `generation_options.py`의 350줄 한도를 넘기지 않도록 별도 모듈로 둔다.
"""

from __future__ import annotations

from typing import Any, Dict, List


CONTROLNET_OPTION_SPECS: List[Dict[str, Any]] = [
    {
        "field": "controlnet",
        "cli_flag": "--controlnet",
        "label": "ControlNet 구도 가이드",
        "tooltip": "포즈 DB에 controlnets(OpenPose/Depth 등) 정의가 있는 포즈에만 적용 (정의 없는 포즈는 영향 없음, CLI 해제: --no-controlnet)",
        "default": True,
        "widget": "checkbox",
    },
    {
        "field": "controlnet_model",
        "cli_flag": "--controlnet-model",
        "label": "기본 ControlNet 모델",
        "tooltip": "슬롯에 model이 없을 때 쓸 ComfyUI models/controlnet 파일명 (비워두고 슬롯에도 없으면 해당 슬롯 생략)",
        "default": None,
        "widget": "text",
        "placeholder": "예: controlnet-union-sdxl-1.0.safetensors",
    },
    {
        "field": "controlnet_strength_scale",
        "cli_flag": "--controlnet-strength-scale",
        "label": "ControlNet 강도 배율",
        "tooltip": "모든 ControlNet 슬롯 strength에 곱하는 전역 배율 (1.0=포즈 설정 그대로, 0=사실상 끔)",
        "default": 1.0,
        "widget": "float",
        "min": 0.0,
        "max": 2.0,
        "step": 0.05,
    },
]
