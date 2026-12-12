"""
plepa_engine.services.multi_char_options
다인(3P/백합) 페어링 생성 옵션의 삼위일체(Trinity Sync) 메타데이터.

`generation_options.GENERATION_OPTION_SPECS`에 한 줄(`*MULTI_CHAR_OPTION_SPECS`)로 펼쳐 넣는다.
"""

from __future__ import annotations

from typing import Any, Dict, List


MULTI_CHAR_OPTION_SPECS: List[Dict[str, Any]] = [
    {
        "field": "co_char",
        "cli_flag": "--co-char",
        "label": "다인 포즈 페어 캐릭터",
        "tooltip": "3P/백합 등 다인 포즈(139/209) 생성 시 함께 등장할 2번째 로스터 캐릭터 prefix (미지정 시 다인 포즈 자동 스킵)",
        "default": None,
        "widget": "text",
        "placeholder": "예: yur 또는 mik",
    },
]
