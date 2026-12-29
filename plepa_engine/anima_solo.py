"""
plepa_engine.anima_solo
애니마 전용 1인 범용 포즈(코드 U01~) 읽기. 한 장을 여러 채팅 장면에 돌려 쓰도록 표정과 동작을 크게 잡은 묶음입니다.

자료는 data/anima_poses/general.json에 있습니다. 소품과 상대가 없고, 옷과 생김새는 캐릭터 설정을 그대로 씁니다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict

from plepa_engine.config import DATA_DIR
from plepa_engine.models import PoseEntry

GENERAL_POSE_FILE = DATA_DIR / "anima_poses" / "general.json"
GENERAL_SECTION = "general_poses"
SCENES_FLAG_KEY = "scenes"


def load_general_entries(path: Path = GENERAL_POSE_FILE) -> Dict[str, PoseEntry]:
    """범용 포즈를 {코드: PoseEntry}로 읽습니다. 자료가 없으면 빈 목록입니다."""
    path = Path(path)
    if not path.is_file():
        return {}
    poses = json.loads(path.read_text(encoding="utf-8"))["poses"]
    return {
        code: PoseEntry.from_dict(code, GENERAL_SECTION, {
            "label": item["label"], "prompt": item["prompt"],
            "description": f"{item['group']} · 어울리는 장면: {', '.join(item['scenes'])}",
            "required_outfit": "default", "flags": {SCENES_FLAG_KEY: list(item["scenes"])},
        })
        for code, item in poses.items()
    }
