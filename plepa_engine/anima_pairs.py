"""
plepa_engine.anima_pairs
애니마 전용 2~3인 포즈: 포즈 목록 읽기, 자리 배정, 사람별 프롬프트, 영역·깊이 가이드 준비.

포즈 자료는 data/anima_poses에 있습니다(코드 P01~). 전체 문구에는 동작과 배경만 적고, 생김새와 옷은
사람 모양 영역에만 적어 서로 섞이지 않게 합니다. 자세와 위치는 깊이 가이드가 잡습니다.
"""

from __future__ import annotations

import itertools
import json
import os
import re
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from plepa_engine.anima_outfit import outfit_phrases
from plepa_engine.config import DATA_DIR
from plepa_engine.controlnet import ResolvedControlNet
from plepa_engine.models import CharacterAppearance, CharacterConfig, PoseEntry
from plepa_engine.multi_character import extract_character_traits

PAIR_POSE_DIR = DATA_DIR / "anima_poses"
LIBRARY_FILE_NAME = "poses.json"
PAIR_SECTION = "pair_poses"
PAIR_FLAG_KEY = "anima_pair"
DEPTH_MODEL = "anima-lllite-depth-1.safetensors"
DEPTH_STRENGTH = 1.0
DEPTH_END = 0.6
FULL_BODY_ENV = "PLEPA_PAIR_FULL"
DEFAULT_PARTNER_PREFIX = "mob"
MAX_CO_CHARS = 2
PAIR_SUBFOLDER = "03_pairs"

_DEFAULT_PARTNER_TAGS = (
    "tall adult male, short messy black hair, clean jawline, dark casual jacket over black collared shirt, "
    "dark trousers, natural healthy anime skin, (hair over eyes:1.45), (bangs covering eyes:1.4), "
    "(shaded face:1.35), (dark shadow over upper face:1.3), (faceless male:1.35), "
    "very short hair, eyes completely hidden by bangs, no visible eyes"
)
_BODY_TAGS = {
    "female": "1girl",
    "male": "1boy, adult man",
    "otokonoko": "1boy, adult, otokonoko",
}
_NEGATIVE = "see-through, wet clothes, hand on another's thigh"
# 납작한 가슴 문구가 강해 재킷 안 셔츠가 벌어지기 쉽습니다. 일부러 풀어 입은 옷이 있으면 넣지 않습니다.
_CLOSED_SHIRT = "open shirt, unbuttoned shirt, bare chest, topless male"
_OPEN_OUTFIT_RE = re.compile(r"\b(?:unbuttoned|open (?:shirt|blouse|collar)|cleavage|bare chest)\b", re.IGNORECASE)
_ANIMAL_EARS_RE = re.compile(r"\b(?:cat|fox|dog|wolf|rabbit|bunny|animal) ears\b", re.IGNORECASE)
# 붙어 있는 포즈에서는 인물 영역의 머리 문구가 약해 묶은 머리가 풀립니다. 전체 문구와 네거티브에도 적어야 유지됩니다.
_HAIR_UP = "hair bun, hair up"
_HAIR_UP_NEGATIVE = "long hair, hair down, ponytail"
_HAIR_UP_RE = re.compile(r"\b(?:(?:hair|chignon|low|high|side|single) bun|in an? (?:[\w-]+ )?bun|chignon|updo|hair up)\b", re.IGNORECASE)
_HAIR_DOWN_RE = re.compile(r"\b(?:half[- ]up|half[- ]updo|hair down|ponytail|twintails|double bun)\b", re.IGNORECASE)
_LONG_HAIR_RE = re.compile(r"\blong (?:[\w-]+ ){0,3}hair\b", re.IGNORECASE)
# 기본 상대역의 눈도 영역 문구만으로는 자주 드러납니다. 다른 남자·오토코노코가 있으면 그 눈까지 가려지므로 넣지 않습니다.
_HIDDEN_EYES = "faceless male, male eyes covered by hair"
_HIDDEN_EYES_NEGATIVE = "male eyes"
_BODY_NOUNS = {"female": "woman", "male": "man", "otokonoko": "otokonoko"}
# 다리가 치마에 가려진 가이드에 짧은 하의를 입히면 다리가 꼬입니다. 긴 하의가 아니면 다리가 보이는 가이드로 바꿉니다.
_LONG_BOTTOM_RE = re.compile(
    r"\b(?:long|maxi|ankle[- ]length|floor[- ]length)[- ](?:\w+[- ]){0,2}(?:skirt|dress)\b|\b(?:gown|hanbok|kimono|yukata|hakama|robe)\b",
    re.IGNORECASE,
)
_COUNT_WORDS = {2: "two", 3: "three"}
# 자리의 몸과 인물의 몸이 다를 때의 어울림 점수. 가이드의 가슴·어깨 윤곽이 남기 때문에 같은 몸을 우선합니다.
_FIT = {("otokonoko", "female"): 2, ("female", "otokonoko"): 2, ("otokonoko", "male"): 1, ("male", "otokonoko"): 1}


@dataclass(frozen=True)
class PairPrompts:
    """다인 포즈 1장의 프롬프트. regions는 (문구, 영역 그림 경로) 목록입니다."""

    positive: str
    negative_add: str
    regions: Tuple[Tuple[str, Path], ...]
    file_label: str = ""
    depth: str = ""


@dataclass(frozen=True)
class PairGuides:
    """워크플로우에 바로 넣을 값. depth가 None이면 깊이 가이드를 쓰지 않습니다."""

    regions: Tuple[Tuple[str, str], ...]
    depth: Optional[ResolvedControlNet]


@lru_cache(maxsize=4)
def _read_library(path: str, mtime_ns: int) -> Dict[str, Any]:
    del mtime_ns  # 파일이 바뀌면 다시 읽도록 캐시 키에만 씁니다.
    return json.loads(Path(path).read_text(encoding="utf-8"))["poses"]


def with_framing(item: Dict[str, Any]) -> Dict[str, Any]:
    """허벅지 위로 당긴 가이드(close)가 있으면 그것을 씁니다. 발끝까지 필요하면 환경 변수 PLEPA_PAIR_FULL=1로 끕니다."""
    close = item.get("close")
    if not close or os.environ.get(FULL_BODY_ENV) == "1":
        return item
    slots = [{**slot, "mask": mask} for slot, mask in zip(item["slots"], close["masks"])]
    texts = {k: re.sub(r"\bfull body\b", "cowboy shot", item.get(k) or "") for k in ("prompt", "region_prompt")}
    return {**item, **texts, "size": close["size"], "depth": close["depth"], "slots": slots}


def load_pair_entries(library_dir: Path = PAIR_POSE_DIR) -> Dict[str, PoseEntry]:
    """애니마 다인 포즈를 {코드: PoseEntry}로 읽습니다. 자료가 없으면 빈 목록입니다."""
    path = Path(library_dir) / LIBRARY_FILE_NAME
    if not path.is_file():
        return {}
    entries: Dict[str, PoseEntry] = {}
    for code, item in _read_library(str(path), path.stat().st_mtime_ns).items():
        item = with_framing(item)
        meta = {**item, "dir": str(library_dir)}
        entries[code] = PoseEntry.from_dict(code, PAIR_SECTION, {
            "label": item["label"], "prompt": item["prompt"], "description": item.get("note", ""),
            "required_outfit": "default", "flags": {"multi_char": True, PAIR_FLAG_KEY: meta},
        })
    return entries


def pair_meta(pose: Any) -> Optional[Dict[str, Any]]:
    flags = getattr(pose, "flags", None)
    return flags.get(PAIR_FLAG_KEY) if isinstance(flags, dict) else None


def pair_size(pose: Any) -> Optional[Tuple[int, int]]:
    """가이드와 같은 크기. 비율이 달라지면 자세가 찌그러지므로 이 크기로만 만듭니다."""
    meta = pair_meta(pose)
    return (int(meta["size"][0]), int(meta["size"][1])) if meta else None


def default_partner() -> CharacterConfig:
    """남자 자리가 비었을 때 넣는, 눈이 앞머리에 가려진 기본 상대역."""
    return CharacterConfig(
        prefix=DEFAULT_PARTNER_PREFIX, name="기본 상대역", gender="male",
        appearance=CharacterAppearance(face_and_hair="", physique="", outfit=""), sdxl_positive=_DEFAULT_PARTNER_TAGS,
    )


def resolve_co_chars(expr: Any, char_svc: Any, roster: str) -> List[CharacterConfig]:
    """--co-char 값(쉼표로 최대 2명)을 캐릭터로 바꿉니다. mob은 기본 상대역입니다."""
    tokens = [t.strip() for t in str(expr or "").split(",") if t.strip()]
    if len(tokens) > MAX_CO_CHARS:
        raise ValueError(f"--co-char에는 최대 {MAX_CO_CHARS}명까지 적을 수 있습니다: {expr}")
    return [
        default_partner() if t.lower() == DEFAULT_PARTNER_PREFIX else char_svc.resolve_characters(t, roster=roster)[0][0]
        for t in tokens
    ]


def _body(char: Any) -> str:
    gender = str(getattr(char, "gender", "") or "").strip().lower()
    return gender if gender in _BODY_TAGS else "female"


def resolve_cast(char: Any, co_chars: Sequence[Any], pose: Any) -> Tuple[Optional[List[Any]], str]:
    """자리 순서대로 인물을 배정합니다. 배정할 수 없으면 (None, 이유)를 돌려줍니다.

    몸이 자리와 가장 잘 맞는 조합을 고르고, 남은 남자 자리에는 기본 상대역을 넣습니다.
    """
    slots = pair_meta(pose)["slots"]
    people = [char] + [c for c in co_chars if c.prefix != char.prefix]
    if len(people) > len(slots):
        people = people[:len(slots)]
    best: Optional[Tuple[int, Tuple[int, ...]]] = None
    for places in itertools.permutations(range(len(slots)), len(people)):
        if any(s["body"] != "male" for i, s in enumerate(slots) if i not in places):
            continue
        pairs = [(_body(p), slots[i]["body"]) for p, i in zip(people, places)]
        score = sum(3 if a == b else _FIT.get((a, b), 0) for a, b in pairs)
        if best is None or score > best[0]:
            best = (score, places)
    if best is None:
        needed = sum(s["body"] != "male" for s in slots)
        return None, f"--co-char에 함께 나올 캐릭터가 더 필요합니다(남자 자리를 뺀 {needed}명)"
    cast: List[Any] = [None] * len(slots)
    for person, i in zip(people, best[1]):
        cast[i] = person
    return [c or default_partner() for c in cast], ""


def cast_notes(cast: Sequence[Any], pose: Any) -> List[str]:
    """그리기 전에 알려 줄 주의점: 검증이 덜 된 포즈, 남자 자리에 들어간 오토코노코."""
    meta = pair_meta(pose)
    notes = [meta["note"]] if meta.get("status") == "check" and meta.get("note") else []
    for person, slot in zip(cast, meta["slots"]):
        if slot["body"] == "male" and _body(person) == "otokonoko":
            notes.append(f"{person.prefix}가 남자 자리에 들어가 머리색과 얼굴이 바뀌기 쉽습니다. 남자 역할과 짝을 짓거나 따로 뽑으세요")
    return notes


def pair_file_label(char: Any, cast: Sequence[Any], pose: Any) -> str:
    """상대가 바뀌면 다른 파일이 되도록 포즈 이름 뒤에 상대를 붙입니다. 갤러리가 읽는 `캐릭터_코드` 순서는 지킵니다."""
    return " ".join([pose.label, "with"] + [c.prefix for c in cast if c.prefix != char.prefix])


def _replace_nouns(text: str, slots: Sequence[Dict[str, Any]], cast: Sequence[Any]) -> str:
    """동작 문구의 man/woman을 그 자리에 실제로 배정된 몸으로 바꿉니다."""
    nouns = {_BODY_NOUNS[s["body"]]: _BODY_NOUNS[_body(c)] for s, c in zip(slots, cast)}
    return re.sub(r"\b(?:man|woman)\b", lambda m: nouns.get(m.group(0), m.group(0)), text)


def _count_text(cast: Sequence[Any]) -> str:
    girls = sum(_body(c) == "female" for c in cast)
    boys = len(cast) - girls
    parts = [f"{_COUNT_WORDS[len(cast)]} adult people"]
    parts += [f"{n}{word}{'s' if n > 1 else ''}" for n, word in ((boys, "boy"), (girls, "girl")) if n]
    return ", ".join(parts)


def _look(char: Any) -> str:
    traits = extract_character_traits(char, nude=False)
    if not traits:
        look = char.appearance
        traits = ", ".join(t for t in (look.face_and_hair, look.physique, look.outfit) if t)
    traits = re.sub(r"\bteenage (girl|boy)\b", r"adult \1", traits, flags=re.IGNORECASE)
    return f"{_BODY_TAGS[_body(char)]}, {traits}, fully clothed"


def _all_hair_up(cast: Sequence[Any]) -> bool:
    """여자가 모두 올림머리이고 머리를 내린 사람이 없는지. 섞여 있으면 전체 문구가 다른 사람 머리까지 바꿉니다."""
    looks = [(_body(c), _look(c)) for c in cast]
    tied = [bool(_HAIR_UP_RE.search(look)) and not _HAIR_DOWN_RE.search(look) for _, look in looks]
    loose = any(not up and (body == "female" or _HAIR_DOWN_RE.search(look) or _LONG_HAIR_RE.search(look))
                for up, (body, look) in zip(tied, looks))
    return any(tied) and not loose


def _only_default_men(cast: Sequence[Any]) -> bool:
    """남자가 있고, 그 남자가 모두 기본 상대역인지."""
    men = [c for c in cast if _body(c) != "female"]
    return bool(men) and all(c.prefix == DEFAULT_PARTNER_PREFIX for c in men)


_SMALL_CHEST_RE = re.compile(
    r"\b(?:small breasts|small soft breasts|subtle a-cup|a-cup|petite chest|slender flat)\b",
    re.IGNORECASE,
)


def _guide_files(meta: Dict[str, Any], cast: Sequence[Any]) -> Tuple[str, List[str]]:
    """쓸 깊이 그림과 자리별 영역 그림. 짧은 하의·소가슴 전용 가이드가 따로 있으면 체형·옷에 맞춰 고릅니다."""
    masks = [slot["mask"] for slot in meta["slots"]]
    small = meta.get("small_chest")
    if small:
        target = cast[small["slot"]]
        if _body(target) == "otokonoko" or _SMALL_CHEST_RE.search(_look(target)):
            return small["depth"], list(small["masks"])
    short = meta.get("short_bottom")
    if not short or _LONG_BOTTOM_RE.search(_look(cast[short["slot"]])):
        return meta["depth"], masks
    masks[short["slot"]] = short["mask"]
    return short["depth"], masks


def assemble_pair_prompts(cast: Sequence[Any], pose: Any, *, bg_prompt: str = "", custom_pos: Optional[str] = None) -> PairPrompts:
    """전체 문구(동작·배경)와 사람별 영역 문구(그 사람의 동작·생김새·옷)를 만듭니다."""
    meta = pair_meta(pose)
    slots, base = meta["slots"], Path(meta["dir"])
    action = _replace_nouns(meta["prompt"], slots, cast)
    region_action = _replace_nouns(meta.get("region_prompt") or meta["prompt"], slots, cast)
    extras = [t.strip(" ,") for t in (bg_prompt or meta["background"], custom_pos or "") if t and t.strip(" ,")]
    hair_up = _all_hair_up(cast)
    if hair_up:
        extras.append(_HAIR_UP)
    if len(cast) == 2:  # 3인은 시험하지 않아 넣지 않습니다.
        extras += outfit_phrases([_look(c) for c in cast if _body(c) == "female"])
    hide_eyes = _only_default_men(cast)
    if hide_eyes:
        extras.append(_HIDDEN_EYES)
    positive = ", ".join(["masterpiece, best quality, safe", _count_text(cast), action] + extras)
    depth, masks = _guide_files(meta, cast)
    regions = tuple(
        (", ".join(t for t in (slot["action"], region_action, _look(person)) if t), base / mask)
        for slot, person, mask in zip(slots, cast, masks)
    )
    negative = [_NEGATIVE] + ([_HAIR_UP_NEGATIVE] if hair_up else []) + ([_HIDDEN_EYES_NEGATIVE] if hide_eyes else [])
    if not any(_ANIMAL_EARS_RE.search(text) for text, _ in regions):
        negative.append("animal ears")
    if any(_body(c) == "otokonoko" for c in cast) and not any(_OPEN_OUTFIT_RE.search(_look(c)) for c in cast):
        negative.append(_CLOSED_SHIRT)
    if all(_body(c) != "female" for c in cast):
        negative.append("large breasts, medium breasts")
    return PairPrompts(positive, ", ".join(negative), regions, depth=depth)


def item_prompts(char: Any, pose: Any, co_chars: Sequence[Any], params: Any, bg_prompt: str) -> Tuple[Any, ...]:
    """배치 항목 1개분: (긍정, 추가 네거티브, 누드 여부, PairPrompts, 인원, 파일 이름 앞부분)."""
    cast, _ = resolve_cast(char, co_chars, pose)
    pair = assemble_pair_prompts(cast, pose, bg_prompt=bg_prompt, custom_pos=params.custom_pos)
    pair = replace(pair, file_label=pair_file_label(char, cast, pose))
    negative = ", ".join(t for t in (pair.negative_add, params.custom_neg) if t)
    return pair.positive, negative, False, pair, len(cast), char.prefix


def prepare_guides(prompts: PairPrompts, pose: Any, params: Any, client: Any) -> PairGuides:
    """영역·깊이 그림을 ComfyUI에 올립니다. dry-run과 mock에서는 파일 이름만 씁니다."""
    offline = client is None or params.dry_run or params.mock

    def remote(path: Path) -> str:
        if not path.is_file():
            raise FileNotFoundError(f"다인 포즈 자료가 없습니다: {path}")
        return path.name if offline else client.upload_image(path)

    meta = pair_meta(pose)
    scale = getattr(params, "controlnet_strength_scale", 1.0)
    strength = round(DEPTH_STRENGTH * float(1.0 if scale is None else scale), 3)
    depth = None
    if getattr(params, "controlnet", True) and strength > 0:
        path = Path(meta["dir"]) / (prompts.depth or meta["depth"])
        depth = ResolvedControlNet(
            type="depth", image_name=remote(path), model=DEPTH_MODEL, is_union=False, union_type="",
            strength=strength, start_percent=0.0, end_percent=DEPTH_END, source=str(path),
        )
    return PairGuides(tuple((text, remote(mask)) for text, mask in prompts.regions), depth)
