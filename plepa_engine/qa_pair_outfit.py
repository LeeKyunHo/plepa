"""
plepa_engine.qa_pair_outfit
애니마 2~3인 포즈에서 사람마다 잘라 옷 색, 소매, 목선, 치마 길이가 설정과 같은지 보는 경고.

전체 그림의 태그로는 누구 옷인지 알 수 없어, 포즈의 영역 그림으로 한 사람씩 잘라 읽습니다.
기준값은 2026-12-30에 눈으로 판정한 여자 쪽 42장으로 정했습니다. 남자 쪽은 확인하지 않아 검사하지 않습니다.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

from PIL import Image

from plepa_engine.qa_tags import _COLOR_KO, expected_garments, read_tags, split_phrases

logger = logging.getLogger(__name__)

SEEN = 0.50        # 설정과 다른 모양이 뚜렷이 보임
UNSEEN = 0.30      # 설정한 모양이 거의 안 보임
COLOR_SEEN = 0.70  # 옆 사람 옷이 조금 걸쳐도 넘지 않는 값
COLOR_LEAD = 0.40  # 다른 색이 설정한 색보다 이만큼 더 뚜렷해야 함
LONG_DRESS = 0.25
SKIRT_GONE = 0.10
# 검정·갈색·파랑·회색은 조명에 따라 서로 바뀌어 보이므로 뚜렷한 색만 봅니다.
_VIVID_HAIR_KO = {"red": "빨간색", "pink": "분홍색", "blonde": "금발", "green": "초록색", "purple": "보라색"}
_VIVID_HAIR = tuple(_VIVID_HAIR_KO)
_PLAIN_HAIR = ("black", "blue", "brown", "grey", "white", "silver")
_MALE_RE = re.compile(r"\b(?:1boy|male|man|otokonoko)\b", re.IGNORECASE)


def crop_person(image: Image.Image, mask_path: Path) -> Image.Image:
    """영역 그림에서 흰 부분을 감싸는 네모로 잘라냅니다."""
    with Image.open(mask_path) as raw:
        box = raw.convert("L").resize(image.size).point(lambda v: 255 if v > 127 else 0).getbbox()
    return image.crop(box) if box else image


def outfit_changes(tags: Dict[str, float], look: str) -> List[str]:
    """한 사람의 태그와 설정 문구를 비교해 달라진 곳을 적습니다."""
    phrases = split_phrases(look)
    text = ", ".join(phrases)

    def seen(*names: str) -> float:
        return max(tags.get(n, 0.0) for n in names)

    changes: List[str] = []
    for garment, color in expected_garments(phrases):
        if not color or garment.zone not in ("upper", "dress"):
            continue
        wanted = tags.get(f"{color}_{garment.color_noun}", 0.0)
        other = max((c for c in _COLOR_KO if c != color), key=lambda c: tags.get(f"{c}_{garment.color_noun}", 0.0))
        score = tags.get(f"{other}_{garment.color_noun}", 0.0)
        if score >= COLOR_SEEN and score - wanted >= COLOR_LEAD:
            changes.append(f"{garment.label} 색이 {_COLOR_KO[color]}이 아니라 {_COLOR_KO[other]}으로 보임")
    long, short = seen("long_sleeves"), seen("short_sleeves")
    if re.search(r"\bshort[- ]sleeve", text) and long >= SEEN and short < UNSEEN:
        changes.append("반소매가 긴소매로 보임")
    elif re.search(r"\blong[- ]sleeve", text) and short >= SEEN and long < UNSEEN:
        changes.append("긴소매가 반소매로 보임")
    if re.search(r"\b(?:neckline|scoop neck|v-neck|unbuttoned)\b", text) and "turtleneck" not in text and seen("turtleneck") >= SEEN:
        changes.append("트인 목선이 터틀넥으로 보임")
    if re.search(r"\bmini ?dress\b", text) and seen("long_dress") >= LONG_DRESS:
        changes.append("짧은 원피스가 길게 보임")
    if re.search(r"\bskirt\b", text) and seen("skirt") < SKIRT_GONE and seen("pants") >= COLOR_SEEN:
        changes.append("치마가 안 보이거나 바지로 보임")
    if "cardigan" not in text and seen("cardigan") >= SEEN:
        changes.append("없던 가디건이 보임")
    hair = {w for phrase in phrases if re.search(r"\bhair\b", phrase) for w in phrase.split()}
    if hair & set(_VIVID_HAIR + _PLAIN_HAIR):
        for color, name in _VIVID_HAIR_KO.items():
            if color not in hair and seen(f"{color}_hair") >= SEEN and seen(*(f"{c}_hair" for c in hair)) < UNSEEN:
                changes.append(f"머리 색이 {name}으로 보임")
    return changes


def pair_outfit_warnings(image_path: Path, regions: Sequence[Tuple[str, Path]]) -> List[str]:
    """여자마다 옷이 달라졌는지 봅니다. 검사하지 못하면 빈 목록이며 생성은 계속됩니다."""
    warnings: List[str] = []
    if not regions:
        return warnings
    try:
        with Image.open(image_path) as raw:
            image = raw.convert("RGB")
        for index, (look, mask) in enumerate(regions, start=1):
            if _MALE_RE.search(look):
                continue
            changes = outfit_changes(read_tags(crop_person(image, mask)), look)
            warnings += [f"의상: {index}번째 사람의 {change}" for change in changes]
    except Exception as exc:  # 감지 모델이 없거나 그림을 못 읽어도 생성은 막지 않는다
        logger.warning("[2인 옷 검사 생략] %s: %s", type(exc).__name__, exc)
    return warnings
