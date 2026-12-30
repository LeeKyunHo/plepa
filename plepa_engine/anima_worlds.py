"""
plepa_engine.anima_worlds
애니마 세계관 포즈. 세계관 파일 하나(data/anima_poses/worlds/{id}.json)가 장소와 전용 포즈를 갖고, 범용 포즈(U)도 그 세계관으로 옮깁니다.

- 전용 포즈: `R01`처럼 세계관 글자 + 번호. 표현식은 세계관 id (예: `fantasy`)
- 옮긴 범용 포즈: `RU01`처럼 세계관 글자 + 범용 코드. 표현식은 `{id}_general` (예: `fantasy_general`)
포즈 문구에는 동작과 소품만 두고 배경은 장소 이름으로 따로 고릅니다. 만드는 법은 docs/애니마/세계관_포즈_가이드.md에 있습니다.
"""

from __future__ import annotations

import json
import re
from dataclasses import replace
from pathlib import Path
from typing import Any, Dict, List, Optional

from plepa_engine import anima_pairs
from plepa_engine.anima_solo import GENERAL_SECTION, SCENES_FLAG_KEY, load_general_entries
from plepa_engine.config import DATA_DIR
from plepa_engine.models import PoseEntry

WORLD_DIR = DATA_DIR / "anima_poses" / "worlds"
WORLD_SECTION = "world_poses"
WORLD_GENERAL_SECTION = "world_general_poses"
WORLD_FLAG = "world"
PLACE_FLAG = "world_place"
# 다른 포즈 묶음이 이미 쓰는 첫 글자
RESERVED_PREFIXES = frozenset("ABCDEFGINPSU")
_PLAIN_BACKGROUND_RE = re.compile(r",\s*simple background\b|,\s*soft lighting\b")


def load_worlds(folder: Path = WORLD_DIR) -> Dict[str, Dict[str, Any]]:
    """{세계관 id: 자료}. 파일 이름이 id입니다. 글자가 겹치거나 장소 이름이 틀리면 ValueError입니다."""
    worlds: Dict[str, Dict[str, Any]] = {}
    used: Dict[str, str] = {}
    for path in sorted(Path(folder).glob("*.json")):
        world = json.loads(path.read_text(encoding="utf-8"))
        prefix = world["prefix"]
        if not re.fullmatch(r"[A-Z]", prefix) or prefix in RESERVED_PREFIXES or prefix in used:
            raise ValueError(f"{path.name}: 글자 '{prefix}'는 쓸 수 없습니다 (이미 쓰는 글자: {''.join(sorted(RESERVED_PREFIXES | set(used)))})")
        used[prefix] = path.stem
        places = [world["default_place"], *world.get("general_places", {}).values(), *(p["place"] for p in world["poses"].values())]
        missing = sorted(set(places) - set(world["places"]))
        if missing:
            raise ValueError(f"{path.name}: places에 없는 장소 {missing}")
        worlds[path.stem] = world
    return worlds


def _entry(code: str, section: str, world_id: str, world: Dict[str, Any], place: str, data: Dict[str, Any]) -> PoseEntry:
    spot = world["places"][place]
    return PoseEntry.from_dict(code, section, {
        "label": data["label"], "prompt": data["prompt"], "required_outfit": "default", "mob_tier": 0,
        "negative_add": world.get("negative", ""),
        "description": f"{world['label']} · {spot['label']} · 어울리는 장면: {', '.join(data['scenes'])}",
        "flags": {WORLD_FLAG: world_id, PLACE_FLAG: spot["prompt"], SCENES_FLAG_KEY: list(data["scenes"])},
    })


def _motion(item: Dict[str, Any], general: Dict[str, PoseEntry]) -> str:
    """전용 포즈의 동작 문구. `based_on`이 있으면 검증된 범용 동작에 문구를 덧붙입니다."""
    base = item.get("based_on")
    if not base:
        return item["prompt"]
    motion = _PLAIN_BACKGROUND_RE.sub("", general[base].prompt)
    return ", ".join(t for t in (motion, item.get("prompt", "")) if t)


def load_world_entries(folder: Path = WORLD_DIR, general: Optional[Dict[str, PoseEntry]] = None) -> Dict[str, PoseEntry]:
    """모든 세계관의 전용 포즈와 옮긴 범용 포즈를 {코드: PoseEntry}로 읽습니다."""
    general = load_general_entries() if general is None else general
    entries: Dict[str, PoseEntry] = {}
    for world_id, world in load_worlds(folder).items():
        for code, item in world["poses"].items():
            entries[code] = _entry(code, WORLD_SECTION, world_id, world, item["place"], {**item, "prompt": _motion(item, general)})
        for u_code, pose in general.items():
            code = f"{world['prefix']}{u_code}"
            place = world.get("general_places", {}).get(u_code, world["default_place"])
            entries[code] = _entry(code, WORLD_GENERAL_SECTION, world_id, world, place, {
                "label": f"{world['label']} {pose.label}", "prompt": _PLAIN_BACKGROUND_RE.sub("", pose.prompt),
                "scenes": pose.flags[SCENES_FLAG_KEY],
            })
    return entries


def world_of(pose: Any) -> str:
    flags = getattr(pose, "flags", None)
    return str(flags.get(WORLD_FLAG) or "") if isinstance(flags, dict) else ""


def resolve_world_expr(expr: str, db: Dict[str, PoseEntry]) -> Optional[List[str]]:
    """`fantasy`는 전용 포즈, `fantasy_general`은 옮긴 범용 포즈, `worlds`는 모든 전용 포즈입니다. 해당 없으면 None입니다."""
    name, section = expr, WORLD_SECTION
    if expr.endswith("_general"):
        name, section = expr[: -len("_general")], WORLD_GENERAL_SECTION
    codes = [c for c, p in db.items() if p.section == section and p.is_active and name in (world_of(p), "worlds")]
    return sorted(codes) or None


def fixed_background(pose: Any) -> Optional[str]:
    """포즈가 스스로 정한 배경. 세계관 포즈는 장소 문구, 다인 포즈는 자료에 배경이 있어 빈 글자, 나머지는 None입니다."""
    if world_of(pose):
        return pose.flags[PLACE_FLAG]
    return "" if anima_pairs.pair_meta(pose) else None


def dress(pose: PoseEntry, char: Any) -> PoseEntry:
    """캐릭터의 `outfits`에 세계관 id와 같은 칸이 있으면 그 옷을 입힙니다. 없으면 평소 옷 그대로입니다."""
    world = world_of(pose)
    return replace(pose, required_outfit=world) if world and (getattr(char, "outfits", None) or {}).get(world) else pose


def negative_for(pose: Any, custom: Optional[str]) -> str:
    """세계관에 어울리지 않는 것을 막는 부정 문구에 사용자가 준 부정 문구를 더합니다."""
    return ", ".join(t for t in (pose.negative_add if world_of(pose) else "", custom or "") if t.strip())


def is_portrait(pose: Any) -> bool:
    return getattr(pose, "section", "") in (GENERAL_SECTION, WORLD_SECTION, WORLD_GENERAL_SECTION)
