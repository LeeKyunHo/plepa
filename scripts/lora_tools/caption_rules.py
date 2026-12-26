"""WD14 일반 태그 필터링 및 OC LoRA 외형/의상 분리 캡션 규칙."""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

TAGGER_REPO = "SmilingWolf/wd-swinv2-tagger-v3"
REQUIRED_CONFIG_KEYS = {
    "name",
    "trigger_token",
    "identity_tags_to_strip",
    "always_keep_tags",
    "drop_quality_tags",
}
STATE_HAIR_PREFIXES = (
    "wet_", "messy_", "floating_", "wind_", "sweaty_", "damp_",
    "disheveled_", "tousled_", "blowing_", "flying_",
)
DEFAULT_APPEARANCE_HINTS = re.compile(
    r"(?:_hair$|_eyes$|_eyebrows$|_pupils$|_ears$|_horns$|_wings$|_tail$|"
    r"^(?:hair|eye|skin)_|ahoge|twintails|ponytail|sidelocks|bangs|bob_cut|"
    r"hair_ribbon|hairclip|hair_ornament|hair_bow|choker|earrings|necklace|glasses|freckles|mole)"
)
DEFAULT_OUTFIT_HINTS = re.compile(
    r"(?:dress|shirt|blouse|skirt|pants|shorts|jeans|jacket|coat|cardigan|hoodie|sweater|"
    r"swimsuit|bikini|leotard|bunny|maid|kimono|yukata|miko|uniform|lingerie|bra|panties|"
    r"bodysuit|apron|corset|stockings|pantyhose|thighhighs|socks|boots|heels|shoes|babydoll)"
)
OUTFIT_CONCENTRATION_THRESHOLD = 0.40


def normalize_tag(tag: str) -> str:
    return re.sub(r"\s+", "_", str(tag or "").strip().lower())


def load_character_config(config_path: Path) -> Dict[str, Any]:
    data = json.loads(config_path.read_text(encoding="utf-8"))
    missing = REQUIRED_CONFIG_KEYS - set(data.keys())
    if missing:
        raise ValueError(f"캐릭터 설정 필수 필드 누락: {sorted(missing)}")
    trigger = normalize_tag(data["trigger_token"])
    if not trigger or not re.match(r"^[a-z0-9_]+$", trigger):
        raise ValueError(f"유효하지 않은 trigger_token: {data['trigger_token']!r}")
    out = dict(data)
    out["trigger_token"] = trigger
    for key in ("identity_tags_to_strip", "always_keep_tags", "drop_quality_tags"):
        vals = data.get(key)
        if not isinstance(vals, list):
            raise ValueError(f"{key}는 문자열 리스트여야 합니다.")
        out[key] = [normalize_tag(v) for v in vals if normalize_tag(v)]
    out["core_eval_tags"] = [normalize_tag(v) for v in data.get("core_eval_tags", []) if normalize_tag(v)]
    out["outfit_tags_to_watch"] = [normalize_tag(v) for v in data.get("outfit_tags_to_watch", []) if normalize_tag(v)]
    out["state_preserve_tags"] = [normalize_tag(v) for v in data.get("state_preserve_tags", []) if normalize_tag(v)]
    return out


def load_general_tag_set() -> Set[str]:
    """로컬 캐시된 WD14 selected_tags.csv에서 category==0 일반 태그만 반환합니다."""
    from huggingface_hub import hf_hub_download

    csv_path = hf_hub_download(TAGGER_REPO, "selected_tags.csv", local_files_only=True)
    general: Set[str] = set()
    with open(csv_path, encoding="utf-8") as fh:
        for row in csv.DictReader(fh):
            if str(row.get("category", "")).strip() == "0":
                name = normalize_tag(row.get("name", ""))
                if name:
                    general.add(name)
    return general


def _is_state_tag(tag: str, extra_state: Set[str]) -> bool:
    return tag in extra_state or tag.startswith(STATE_HAIR_PREFIXES)


def separate_caption(
    raw_scores: Dict[str, float],
    char_cfg: Dict[str, Any],
    *,
    threshold: float = 0.35,
    general_tags: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """WD14 확률 맵을 외형 제거·의상 유지 규칙에 따라 캡션으로 변환합니다."""
    trigger = char_cfg["trigger_token"]
    strip_set = set(char_cfg["identity_tags_to_strip"])
    keep_set = set(char_cfg["always_keep_tags"])
    drop_quality = set(char_cfg["drop_quality_tags"])
    extra_state = set(char_cfg.get("state_preserve_tags", ()))

    ranked = sorted(
        ((normalize_tag(t), float(s)) for t, s in raw_scores.items() if float(s) >= threshold),
        key=lambda kv: (-kv[1], kv[0]),
    )
    kept: List[str] = []
    stripped: List[str] = []
    filtered_non_general: List[str] = []
    unstripped_appearance_warnings: List[str] = []

    for tag, _ in ranked:
        if general_tags is not None and tag not in general_tags:
            filtered_non_general.append(tag)
            continue
        if tag == trigger:
            continue
        if tag in drop_quality:
            stripped.append(tag)
            continue
        is_state = _is_state_tag(tag, extra_state)
        if tag in keep_set or is_state:
            kept.append(tag)
            continue
        if tag in strip_set:
            stripped.append(tag)
            continue
        kept.append(tag)
        if DEFAULT_APPEARANCE_HINTS.search(tag):
            unstripped_appearance_warnings.append(tag)

    for tag in char_cfg["always_keep_tags"]:
        if tag not in kept and tag != trigger:
            kept.append(tag)

    caption = ", ".join([trigger] + [t.replace("_", " ") for t in kept])
    return {
        "caption": caption,
        "kept_tags": kept,
        "stripped_tags": stripped,
        "filtered_non_general": filtered_non_general,
        "appearance_warnings": sorted(set(unstripped_appearance_warnings)),
    }


def detect_outfit_concentration(
    captions: Iterable[List[str]],
    watch_tags: Optional[Iterable[str]] = None,
    threshold: float = OUTFIT_CONCENTRATION_THRESHOLD,
) -> List[str]:
    """단일 의상 태그가 전체 이미지의 40%를 초과하면 과적합 경고를 반환합니다."""
    rows = list(captions)
    total = len(rows)
    if total == 0:
        return []
    watch = set(normalize_tag(t) for t in (watch_tags or ()))
    counts: Counter[str] = Counter()
    for tags in rows:
        seen = {normalize_tag(t) for t in tags}
        for tag in seen:
            if tag in watch or DEFAULT_OUTFIT_HINTS.search(tag):
                counts[tag] += 1
    warnings: List[str] = []
    for tag, cnt in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])):
        ratio = cnt / total
        if ratio > threshold:
            warnings.append(f"의상 고착 주의: '{tag}' {cnt}/{total} ({ratio * 100:.1f}%) > {threshold * 100:.0f}%")
    return warnings
