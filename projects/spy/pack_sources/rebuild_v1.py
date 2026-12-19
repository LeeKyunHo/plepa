"""
projects.spy.pack_sources.rebuild_v1
모듈별 포즈 소스(01~08)와 메타/배경을
단일 팩 파일 data/pose_packs/spy_noir/v1.json으로 병합 빌드한다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict

SOURCES_DIR = Path(__file__).resolve().parent
ROOT_DIR = SOURCES_DIR.parent.parent.parent
OUT_PATH = ROOT_DIR / "data" / "pose_packs" / "spy_noir" / "v1.json"

PART_FILES = (
    "01_cover.json",
    "02_field.json",
    "03_safehouse.json",
    "04_exclusive.json",
    "05_special.json",
    "06_adult_common.json",
    "07_adult_female.json",
    "08_adult_otokonoko.json",
)


def rebuild() -> Dict[str, Any]:
    meta = json.loads((SOURCES_DIR / "meta_and_backgrounds.json").read_text(encoding="utf-8"))
    poses: Dict[str, Any] = {}
    for fname in PART_FILES:
        part = json.loads((SOURCES_DIR / fname).read_text(encoding="utf-8"))
        overlap = set(poses) & set(part)
        if overlap:
            raise ValueError(f"{fname}에 중복 포즈 코드가 있습니다: {sorted(overlap)}")
        poses.update(part)

    ordered_poses = {k: poses[k] for k in sorted(poses, key=lambda s: int(s))}
    pack_data = {**meta, "poses": ordered_poses}
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    OUT_PATH.write_text(json.dumps(pack_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return pack_data


if __name__ == "__main__":
    built = rebuild()
    print(f"REBUILD_OK: {OUT_PATH} ({len(built['poses'])} poses, {len(built['backgrounds'])} backgrounds)")
