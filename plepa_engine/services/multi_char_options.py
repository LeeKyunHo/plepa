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
        "tooltip": "다인 포즈에 함께 나올 캐릭터 prefix. 애니마 P 포즈는 쉼표로 2명까지 적고, 비우면 남자 자리에 기본 상대역(mob)이 들어갑니다. SDXL 139/209는 1명이 꼭 필요합니다",
        "default": None,
        "widget": "text",
        "placeholder": "예: yur 또는 mob,yur",
    },
]
