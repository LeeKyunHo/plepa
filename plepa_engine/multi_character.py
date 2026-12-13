"""
plepa_engine.multi_character
다인(2girls 백합 / 3P 2girls+1boy) 성인 구도 조립 및 캐릭터 간 네거티브 충돌 해소 모듈.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List, Optional, Sequence, Tuple

from plepa_engine.models import CharacterConfig
from plepa_engine.multi_char_roles import merge_moved_interactions, split_interaction_roles
from plepa_engine.pipeline.constants import _MOB_EYELESS_BANGS_NEG
from plepa_engine.pipeline.negative_base import _ADULT_NEG_STRIP_RE
from plepa_engine.pipeline.tags import _strip_tags_preserving_parens, balance_parens
from plepa_engine.prompt_builder import DEFAULT_SDXL_NEGATIVE, clamp_sdxl_weights, strip_sdxl_outfit_tags

_QUALITY_HEADER = (
    "masterpiece, best quality, newest, absurdres, aesthetic illustration, "
    "delicate anime coloring, soft shaded skin, finely detailed beautiful eyes, balanced body proportions"
)

_NEUTRAL_FACE_DETAILER_POS = (
    "masterpiece, best quality, delicate anime coloring, soft shaded skin, "
    "finely detailed beautiful eyes, flushed cheeks, expressive anime face"
)

_CONFLICT_TRAIT_KEYWORDS = (
    "black hair", "silver hair", "platinum silver hair", "white hair",
    "blonde hair", "brown hair", "red hair", "blue hair", "pink hair",
    "green hair", "purple hair", "long hair", "short hair", "bob hair",
    "short bob hair", "twintails", "ponytail", "hair ribbon", "ribbon",
    "small breasts", "medium breasts", "large breasts", "huge breasts",
    "flat chest", "slender",
)

_EXPRESSION_STRIP_RE = re.compile(
    r",?\s*\b(?:cool calm expression|calm expression|gentle smile|soft smile|expressionless)\b",
    flags=re.IGNORECASE,
)

_DEFAULT_TWO_REGIONS: Tuple[Tuple[float, float, float, float], ...] = (
    (0.0, 0.0, 0.50, 1.0),
    (0.50, 0.0, 0.50, 1.0),
)

_OPPOSING_MARKER_KEYS = (
    "black hair", "silver hair", "white hair", "platinum hair", "blonde hair", "brown hair",
    "red hair", "blue hair", "pink hair", "green hair", "purple hair",
    "long hair", "short hair", "bob hair", "short bob hair", "twintails", "ponytail", "hair ribbon",
    "violet eyes", "dark blue eyes", "blue eyes", "red eyes", "green eyes", "amber eyes", "purple eyes", "golden eyes",
)


@dataclass(frozen=True)
class RegionalPromptSpec:
    """ComfyUI ConditioningSetAreaPercentage·TimestepRange에 전달할 단일 캐릭터 영역 프롬프트."""

    prompt: str
    x: float
    y: float
    width: float
    height: float
    strength: float = 0.75
    negative_prompt: str = ""
    start: float = 0.0
    end: float = 0.45


@dataclass(frozen=True)
class MultiCharPromptResult:
    """다인 구도 조립 결과 (전역 프롬프트 + 영역별 프롬프트 + 통합 네거티브 + 디테일러 프롬프트)."""

    global_positive: str
    negative_prompt: str
    regional_prompts: List[RegionalPromptSpec]
    detailer_positive: str
    expected_girls: int
    include_male: bool


def _clean_comma_list(text: str) -> str:
    text = re.sub(r"\(\s*,\s*", "(", text)
    text = re.sub(r",\s*,+", ", ", text)
    text = re.sub(r"\s*,\s*", ", ", text).strip().strip(",")
    text = re.sub(r",?\s*BREAK\s*,?", " BREAK ", text).strip()
    return balance_parens(text)


def extract_character_traits(char: CharacterConfig, *, nude: bool = True) -> str:
    """캐릭터 설정에서 품질 헤더·1girl·1boy·solo·고정 표정을 제거한 외형(헤어/눈/체형/의상) 태그를 추출합니다."""
    if nude:
        raw = (getattr(char, "sdxl_nude_positive", None) or "").strip()
        if not raw:
            raw = strip_sdxl_outfit_tags(char.sdxl_positive or "")
    else:
        raw = (char.sdxl_positive or "").strip()

    if " BREAK " in raw:
        _, body = raw.split(" BREAK ", 1)
    else:
        body = raw
    body = _strip_tags_preserving_parens(body, r"\b(?:1girl|1boy|solo)\b")
    body = _EXPRESSION_STRIP_RE.sub("", body)
    return _clean_comma_list(body)


def is_multi_char_pose(pose: Any) -> bool:
    """포즈 DB flags에 multi_char=True가 지정된 다인 전용 포즈인지 반환합니다."""
    flags = getattr(pose, "flags", None)
    return bool(isinstance(flags, dict) and flags.get("multi_char"))


def _collect_trait_markers(traits_text: str) -> set[str]:
    low = traits_text.lower()
    found = {kw for kw in _OPPOSING_MARKER_KEYS if kw in low}
    for m in re.finditer(r"\b(black|silver|white|blonde|brown|red|blue|pink|green|purple)\b[^,()]*\bhair\b", low):
        found.add(f"{m.group(1)} hair")
    if re.search(r"\blong\b[^,()]*\bhair\b", low):
        found.add("long hair")
    if re.search(r"\bshort\b[^,()]*\bhair\b", low):
        found.add("short hair")
    if "bob" in low:
        found.update(["bob hair", "short bob hair"])
    if "silver hair" in low or "platinum" in low:
        found.update(["silver hair", "white hair", "platinum hair"])
    return found


def _build_opposing_negative(idx: int, traits_list: Sequence[str]) -> str:
    """타 캐릭터 고유 외형(헤어/눈)이 idx번 영역으로 번지지 않도록 반대 영역 네거티브를 생성합니다."""
    marker_sets = [_collect_trait_markers(t) for t in traits_list]
    own = marker_sets[idx]
    others: set[str] = set()
    for j, mset in enumerate(marker_sets):
        if j != idx:
            others.update(mset)
    diff = sorted(others - own)
    if not diff:
        return ""
    return f"({', '.join(diff)}:1.2)"


def merge_multi_character_negative(
    chars: Sequence[CharacterConfig],
    *,
    include_male: bool = False,
    nude: bool = True,
    extra_neg: str = "",
    expected_girls: Optional[int] = None,
    is_otokonoko_pair: bool = False,
) -> str:
    """참여 캐릭터들의 네거티브를 병합하되 다인 억제·상호 헤어/체형 충돌을 자동 제거합니다."""
    parts: List[str] = []
    seen = set()
    for chunk in [DEFAULT_SDXL_NEGATIVE] + [c.sdxl_negative or "" for c in chars] + [
        getattr(c, "character_negative", "") or "" for c in chars
    ] + ([extra_neg] if extra_neg else []):
        for tag in [t.strip() for t in chunk.split(",") if t.strip()]:
            low = tag.lower()
            if low not in seen:
                seen.add(low)
                parts.append(tag)
    neg = ", ".join(parts)

    # 1. 다인 생성 자체를 막는 solo / multiple girls / threesome 토큰 제거
    multi_strip = (
        r"\b(?:2girls|two girls|multiple girls|extra girl|multiple characters|"
        r"group|threesome|group sex|multiple heads|two heads|solo|single person|one person)\b"
    )
    neg = _strip_tags_preserving_parens(neg, multi_strip)

    # 2. 참여 캐릭터 긍정 외형에 존재하는 헤어/체형 속성이 서로를 억제하지 않도록 해제
    traits_blob = " ".join(extract_character_traits(c, nude=nude).lower() for c in chars)
    active_conflicts = [kw for kw in _CONFLICT_TRAIT_KEYWORDS if kw in traits_blob]
    for m in re.finditer(r"\b(black|silver|white|blonde|brown|red|blue|pink|green|purple)\b[^,()]*\bhair\b", traits_blob):
        active_conflicts.append(f"{m.group(1)} hair")
    if re.search(r"\blong\b[^,()]*\bhair\b", traits_blob):
        active_conflicts.append("long hair")
    if re.search(r"\bshort\b[^,()]*\bhair\b", traits_blob):
        active_conflicts.append("short hair")
    if "bob" in traits_blob:
        active_conflicts.extend(["bob hair", "short bob hair"])
    if "silver hair" in traits_blob or "white hair" in traits_blob:
        active_conflicts.extend(["silver hair", "white hair"])
    if active_conflicts:
        esc = "|".join(sorted({re.escape(k) for k in active_conflicts}, key=len, reverse=True))
        neg = _strip_tags_preserving_parens(neg, rf"\b(?:{esc})\b")

    if nude:
        neg = _ADULT_NEG_STRIP_RE.sub("", neg)
        neg = _strip_tags_preserving_parens(
            neg, r"\b(?:see-through|nude|naked|completely nude|bare shoulders|bare arms|sleeveless|no sleeves)\b"
        )

    n_girls = expected_girls if expected_girls is not None else len(chars)
    if is_otokonoko_pair:
        neg = _strip_tags_preserving_parens(
            neg,
            r"\b(?:1boy|2boys|3boys|masculine|erection|testicles)\b|\bmale\b(?!\s+(?:face|partner|body|head|eyes|pupils|eyelashes|side|hair|clothes))",
        )
        neg = (
            f"{neg}, {_MOB_EYELESS_BANGS_NEG}, "
            "(4boys, group sex, 1girl, 2girls, multiple girls, extra girl, female, breasts, cleavage, pussy:1.25)"
        )
        if include_male:
            neg = f"{neg}, (two penises, 2penises, multiple penises, double penis, extra penis:1.25)"
    elif include_male:
        neg = _strip_tags_preserving_parens(
            neg,
            r"\b(?:1boy|masculine|erection|testicles)\b|\bmale\b(?!\s+(?:face|partner|body|head|eyes|pupils|eyelashes|side|hair|clothes))",
        )
        neg = (
            f"{neg}, {_MOB_EYELESS_BANGS_NEG}, "
            "(2boys, 3boys, multiple boys, two men, extra male, duplicate male:1.25), "
            "(two penises, 2penises, multiple penises, double penis, extra penis:1.25)"
        )
    else:
        neg = f"{neg}, (1boy, male, masculine, penis, beard, mustache:1.25)"

    if n_girls == 2 and not is_otokonoko_pair:
        neg = f"{neg}, (3girls, 4girls, 3+girls, extra girl, crowd:1.25)"
    neg = f"{neg}, (purple background, purple lighting, purple tint, magenta tint:1.2)"

    neg = clamp_sdxl_weights(_clean_comma_list(neg), max_weight=1.25)
    return _clean_comma_list(neg)


def _resolve_regions(count: int, regions: Optional[Sequence[Tuple[float, float, float, float]]]) -> List[Tuple[float, float, float, float]]:
    if regions is not None:
        if len(regions) != count:
            raise ValueError(f"regions 길이({len(regions)})가 캐릭터 수({count})와 다릅니다.")
        return list(regions)
    if count == 2:
        return list(_DEFAULT_TWO_REGIONS)
    step = round(1.0 / max(1, count), 3)
    return [(round(i * step, 3), 0.0, min(1.0, round(step + 0.04, 3)), 1.0) for i in range(count)]


def assemble_multi_character_prompts(
    chars: Sequence[CharacterConfig],
    *,
    scene_prompt: str,
    char_roles: Optional[Sequence[str]] = None,
    include_male: bool = False,
    male_prompt: str = "",
    bg_prompt: str = "",
    nude: bool = True,
    extra_neg: str = "",
    regions: Optional[Sequence[Tuple[float, float, float, float]]] = None,
    region_strength: float = 0.75,
    region_start: float = 0.0,
    region_end: float = 0.45,
    is_otokonoko_pair: bool = False,
) -> MultiCharPromptResult:
    """2명 이상의 로스터 캐릭터(+선택적 남캐 1명)용 전역·영역별 SDXL 프롬프트를 조립합니다."""
    if len(chars) < 2:
        raise ValueError("다인 프롬프트 조립에는 최소 2명의 캐릭터가 필요합니다.")
    if char_roles is not None and len(char_roles) != len(chars):
        raise ValueError(f"char_roles 길이({len(char_roles)})가 캐릭터 수({len(chars)})와 다릅니다.")
    char_roles, moved_roles = split_interaction_roles(char_roles)  # 상호작용 문구는 영역이 아닌 전역에만
    scene_prompt = merge_moved_interactions(scene_prompt, moved_roles)

    n_girls = len(chars)
    if is_otokonoko_pair:
        total_boys = n_girls + (1 if include_male else 0)
        count_tag = f"{total_boys}boys, otokonoko"
    else:
        count_tag = f"{n_girls}girls, 1boy" if include_male else f"{n_girls}girls, yuri"
    nude_tag = "completely nude, naked" if nude else ""

    global_chunks = [p for p in (_QUALITY_HEADER, f"{count_tag}, {scene_prompt}", nude_tag, bg_prompt) if p and p.strip()]
    global_pos = " BREAK ".join([global_chunks[0], ", ".join(global_chunks[1:])])
    if include_male and male_prompt.strip():
        global_pos = f"{global_pos} BREAK {male_prompt.strip()}"
    global_pos = clamp_sdxl_weights(_clean_comma_list(global_pos), max_weight=1.15)

    resolved_regions = _resolve_regions(n_girls, regions)
    traits_list = [extract_character_traits(c, nude=nude) for c in chars]
    regional_specs: List[RegionalPromptSpec] = []
    for idx, (traits, rect) in enumerate(zip(traits_list, resolved_regions)):
        role_desc = (char_roles[idx] if char_roles else "").strip()
        reg_prompt = ", ".join(p for p in (traits, role_desc) if p)
        reg_prompt = clamp_sdxl_weights(_clean_comma_list(reg_prompt), max_weight=1.15)
        reg_neg = _build_opposing_negative(idx, traits_list)
        x, y, w, h = rect
        regional_specs.append(
            RegionalPromptSpec(
                prompt=reg_prompt, x=float(x), y=float(y), width=float(w), height=float(h),
                strength=float(region_strength), negative_prompt=reg_neg,
                start=float(region_start), end=float(region_end),
            )
        )

    neg = merge_multi_character_negative(
        chars, include_male=include_male, nude=nude, extra_neg=extra_neg,
        expected_girls=n_girls, is_otokonoko_pair=is_otokonoko_pair,
    )
    return MultiCharPromptResult(
        global_positive=_clean_comma_list(global_pos),
        negative_prompt=neg,
        regional_prompts=regional_specs,
        detailer_positive=_NEUTRAL_FACE_DETAILER_POS,
        expected_girls=n_girls,
        include_male=include_male,
    )


def assemble_pose_for_pair(
    char1: CharacterConfig,
    char2: CharacterConfig,
    pose: Any,
    *,
    bg_prompt: str = "",
    custom_pos: Optional[str] = None,
    custom_neg: Optional[str] = None,
) -> MultiCharPromptResult:
    """다인 PoseEntry(flags 메타데이터)와 2인 로스터 캐릭터를 조합해 다인 워크플로우 프롬프트를 생성합니다."""
    from plepa_engine.prompt_builder import resolve_pose_outfit_slot

    flags = getattr(pose, "flags", None) or {}
    is_oto = bool(flags.get("is_otokonoko_pair")) or (
        (getattr(char1, "gender", "") or "").lower() == "otokonoko"
        and (getattr(char2, "gender", "") or "").lower() == "otokonoko"
    )
    scene_prompt = pose.get_prompt("otokonoko" if is_oto else "female") if callable(getattr(pose, "get_prompt", None)) else (pose.prompt or "")
    if custom_pos and custom_pos.strip():
        scene_prompt = f"{scene_prompt}, {custom_pos.strip()}"
    extra_neg = ", ".join(p for p in (getattr(pose, "negative_add", "") or "", custom_neg or "") if p and p.strip())
    is_nude = resolve_pose_outfit_slot(pose) == "nude"
    roles = flags.get("char_roles")
    return assemble_multi_character_prompts(
        [char1, char2],
        scene_prompt=scene_prompt,
        char_roles=tuple(roles) if isinstance(roles, (list, tuple)) and len(roles) == 2 else None,
        include_male=bool(flags.get("include_male", False)),
        male_prompt=str(flags.get("male_prompt") or ""),
        bg_prompt=bg_prompt,
        nude=is_nude,
        extra_neg=extra_neg,
        region_strength=float(flags.get("region_strength", 0.70)),
        region_start=float(flags.get("region_start", 0.0)),
        region_end=float(flags.get("region_end", 0.65)),
        is_otokonoko_pair=is_oto,
    )
