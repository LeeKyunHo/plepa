"""
plepa_engine.anima_story
이야기 파일(JSON) 하나를 읽어 장면 순서대로 그림을 계획합니다.

이야기 파일은 등장인물(옷 포함), 장소, 장면 목록을 갖습니다. 장면에는 포즈 코드를 직접 적거나(`pose`)
상황 낱말만 적습니다(`scene`: "추궁", "이별"). 낱말은 포즈 자료의 '어울리는 장면'에서 찾습니다.
형식과 예시는 docs/애니마/스토리_이미지_가이드.md에 있습니다. 그리기는 anima_story_render가 맡습니다.
"""

from __future__ import annotations

import json
import re
import zlib
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

from plepa_engine import anima_pairs, anima_worlds
from plepa_engine.anima_solo import SCENES_FLAG_KEY
from plepa_engine.config import DEFAULT_ROSTER
from plepa_engine.models import CharacterAppearance, CharacterConfig, PoseEntry

_BODY = {"female": "1girl, solo, adult woman", "male": "1boy, solo, adult man", "otokonoko": "1boy, solo, adult, otokonoko"}
_QUALITY = "masterpiece, best quality"
# 캐릭터 설정에 적힌 고정 표정. 장면마다 표정이 달라야 하므로 이야기에서는 뺍니다.
_FIXED_FACE_RE = re.compile(r"\b(?:gaze|look|smile|smiling|expression)\b", re.IGNORECASE)
_CUT_KEYS = frozenset({"who", "pose", "scene", "place", "text", "act", "seed", "extra"})


@dataclass(frozen=True)
class Cut:
    """그림 한 장의 계획. who의 첫 사람이 주인공이고 나머지는 함께 나오는 사람입니다."""

    number: int
    who: Tuple[str, ...]
    pose: str
    background: str
    text: str
    act: str
    seed: int
    extra: str

    @property
    def name(self) -> str:
        return f"{self.number:03d}_{'+'.join(self.who)}_{self.pose}"


def pose_db() -> Dict[str, PoseEntry]:
    """이야기에 쓸 수 있는 포즈: 세계관 포즈와 2~3인 포즈."""
    return {**anima_worlds.load_world_entries(), **anima_pairs.load_pair_entries()}


def story_character(char: CharacterConfig, role: Dict[str, Any]) -> CharacterConfig:
    """이야기에서 입을 옷을 입힌 캐릭터. 원본 설정은 바꾸지 않습니다. outfit이 없으면 원래 모습 그대로입니다."""
    outfit = str(role.get("outfit") or "").strip(" ,")
    if not outfit:
        return replace(char, outfits={})
    look = str(role.get("look") or "").strip(" ,")
    if not look:
        tags = f"{char.appearance.physique}, {char.appearance.face_and_hair}".split(",")
        look = ", ".join(t.strip() for t in tags if t.strip() and not _FIXED_FACE_RE.search(t))
    if not look:
        raise ValueError(f"{char.prefix}: 캐릭터 설정에 appearance가 없어 옷만 바꿀 수 없습니다. cast에 look(머리·눈·체형)을 적으세요")
    body = _BODY.get(str(char.gender or "").lower(), _BODY["female"])
    return replace(
        char, sdxl_positive=f"{_QUALITY} BREAK {body}, {look}, {outfit}", sdxl_nude_positive=None,
        appearance=CharacterAppearance(face_and_hair=look, physique="", outfit=outfit), outfits={"default": outfit},
        outfit_negative="", outfit_negatives={}, signature_accessories=[], profiles={}, active_profile=None,
    )


def load_story(path: Path) -> Dict[str, Any]:
    story = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = [k for k in ("title", "world", "cast", "cuts") if not story.get(k)]
    if missing:
        raise ValueError(f"{Path(path).name}: 빠진 항목 {missing}")
    worlds = anima_worlds.load_worlds()
    if story["world"] not in worlds:
        raise ValueError(f"세계관 '{story['world']}'이 없습니다. 쓸 수 있는 값: {', '.join(worlds)}")
    return story


def load_cast(story: Dict[str, Any], char_svc: Any) -> Dict[str, CharacterConfig]:
    """{이야기 속 이름: 옷을 입은 캐릭터}. 다른 작품(roster)에서 데려올 수 있고, 옷을 갈아입으면 `char`로 같은 인물을 한 번 더 적습니다."""
    cast = {}
    for name, role in story["cast"].items():
        prefix = role.get("char") or name
        if name == anima_pairs.DEFAULT_PARTNER_PREFIX:
            raise ValueError("mob은 기본 상대역 이름이라 cast에 적지 않습니다. 장면의 who에 바로 쓰세요")
        roster = role.get("roster") or story.get("roster") or DEFAULT_ROSTER
        cast[name] = story_character(char_svc.resolve_characters(prefix, roster=roster)[0][0], role)
    return cast


def scene_words(db: Dict[str, PoseEntry], world: str) -> Dict[str, List[str]]:
    """{상황 낱말: 포즈 코드들}. 전용 포즈가 옮긴 범용 포즈보다 앞에 옵니다."""
    words: Dict[str, List[str]] = {}
    mine = [(c, p) for c, p in db.items() if anima_worlds.world_of(p) == world and p.is_active]
    for code, pose in sorted(mine, key=lambda x: (x[1].section != anima_worlds.WORLD_SECTION, x[0])):
        for word in pose.flags[SCENES_FLAG_KEY]:
            words.setdefault(word, []).append(code)
    return words


def fits_place(pose: PoseEntry, background: str) -> bool:
    """전용 포즈는 소품이 제 장소에 묶여 있어(가로등, 술잔) 다른 장소에는 쓰지 않습니다."""
    return not background or pose.section != anima_worlds.WORLD_SECTION or anima_worlds.fixed_background(pose) == background


def pick_pose(word: str, words: Dict[str, List[str]], used: Set[str]) -> str:
    """상황 낱말에 맞는 포즈. 그 인물이 아직 안 쓴 포즈를 먼저 고릅니다."""
    codes = words.get(word) or sorted({c for w, cs in words.items() if word in w or (len(w) > 1 and w in word) for c in cs})
    if not codes:
        raise ValueError(f"상황 '{word}'에 맞는 포즈가 없습니다. 쓸 수 있는 낱말: {', '.join(sorted(words))}")
    return next((c for c in codes if c not in used), codes[0])


def _background(story: Dict[str, Any], place: str) -> str:
    if not place:
        return ""
    own = story.get("places") or {}
    world = anima_worlds.load_worlds()[story["world"]]["places"]
    if place in own:
        return own[place]
    if place in world:
        return world[place]["prompt"]
    raise ValueError(f"장소 '{place}'가 없습니다. 쓸 수 있는 장소: {', '.join([*own, *world])}")


def _check_people(where: str, who: Sequence[str], cast: Dict[str, Any], code: str, pose: Optional[PoseEntry], world: str) -> None:
    unknown = [w for w in who if w not in cast and w != anima_pairs.DEFAULT_PARTNER_PREFIX]
    if not who or unknown or who[0] not in cast:
        raise ValueError(f"{where}: 등장인물이 틀렸습니다 {list(who)}. cast에 있는 이름: {', '.join(cast)}")
    if pose is None:
        raise ValueError(f"{where}: 포즈 '{code}'가 없습니다")
    if anima_worlds.world_of(pose) not in ("", world):
        raise ValueError(f"{where}: 포즈 '{code}'는 다른 세계관의 포즈입니다")
    meta = anima_pairs.pair_meta(pose)
    room = len(meta["slots"]) if meta else 1
    if len(who) > room or (meta and len(who) < 2):
        raise ValueError(f"{where}: 포즈 '{code}'는 {room}인용인데 {len(who)}명을 적었습니다")
    if meta:
        partners = [anima_pairs.default_partner() if w not in cast else cast[w] for w in who[1:]]
        if anima_pairs.resolve_cast(cast[who[0]], partners, pose)[0] is None:
            raise ValueError(f"{where}: 포즈 '{code}'의 자리에 이 인물들을 앉힐 수 없습니다 {list(who)}")


def cut_notes(cut: Cut, cast: Dict[str, CharacterConfig], db: Dict[str, PoseEntry]) -> List[str]:
    """이 장면을 그리기 전에 볼 주의점. 2~3인 포즈에만 있습니다."""
    if not anima_pairs.pair_meta(db[cut.pose]):
        return []
    partners = [cast[w] if w in cast else anima_pairs.default_partner() for w in cut.who[1:]]
    people, _ = anima_pairs.resolve_cast(cast[cut.who[0]], partners, db[cut.pose])
    return anima_pairs.cast_notes(people or [], db[cut.pose])


def plan_cuts(story: Dict[str, Any], cast: Dict[str, CharacterConfig], db: Optional[Dict[str, PoseEntry]] = None) -> List[Cut]:
    """장면 목록을 그림 계획으로 바꿉니다. 틀린 장면이 있으면 그리기 전에 ValueError로 알립니다."""
    db = pose_db() if db is None else db
    words = scene_words(db, story["world"])
    used: Dict[str, Set[str]] = {}
    cuts: List[Cut] = []
    act = ""
    for number, item in enumerate(story["cuts"], 1):
        where = f"{number}번 장면"
        extra_keys = sorted(set(item) - _CUT_KEYS)
        if extra_keys:
            raise ValueError(f"{where}: 모르는 항목 {extra_keys}")
        if bool(item.get("pose")) == bool(item.get("scene")):
            raise ValueError(f"{where}: pose와 scene 가운데 하나만 적으세요")
        who = (item["who"],) if isinstance(item.get("who"), str) else tuple(item.get("who") or ())
        mine = used.setdefault(who[0] if who else "", set())
        place = item.get("place") or ""
        background = _background(story, place)
        here = {w: ok for w, codes in words.items() if (ok := [c for c in codes if fits_place(db[c], background)])}
        code = str(item.get("pose") or pick_pose(item["scene"], here, mine)).upper()
        _check_people(where, who, cast, code, db.get(code), story["world"])
        mine.add(code)
        act = item.get("act") or act
        stable = zlib.crc32("|".join([*who, code, place, item.get("text", "")]).encode("utf-8")) % 1_000_000
        cuts.append(Cut(number, who, code, background, item.get("text", ""), act,
                        int(item.get("seed") or int(story.get("seed", 1)) * 1_000_000 + stable), item.get("extra") or ""))
    return cuts
