"""
plepa_engine.anima_outfit
2인 포즈의 전체 문구에 넣을 짧은 옷 구절("woman in short-sleeved pink mini dress")을 캐릭터 설정에서 만듭니다.

사람별 영역 문구에만 옷을 적으면 자세는 맞아도 색과 소매가 바뀝니다. 길게 적으면 구도가 바뀌므로 옷 이름, 색, 길이, 소매만 남깁니다.
"""

from __future__ import annotations

import re
from typing import List, Sequence

from plepa_engine.qa_tags import _COLORS, GARMENTS, split_phrases

MAX_GARMENTS = 3
_KEEP = frozenset(_COLORS) | {
    "light", "dark", "pale", "short-sleeved", "long-sleeved", "sleeveless", "mini", "midi", "maxi", "long", "short",
    "turtleneck", "off-shoulder", "pencil", "pleated", "denim", "leather", "knit",
}
_SKIP_RE = re.compile(r"\b(?:no|without|through|under|tie|necktie)\b")
_ORDER = {"dress": 0, "upper": 1, "lower": 2}


def short_outfit(look: str) -> str:
    """생김새 문구에서 옷만 골라 짧게 줄입니다. 옷 이름을 찾지 못하면 빈 문자열입니다."""
    found: List[tuple] = []
    seen = set()
    for phrase in split_phrases(look):
        if _SKIP_RE.search(phrase):
            continue
        hits = [(m, g) for g in GARMENTS if g.zone in _ORDER for m in re.finditer(g.pattern, phrase)]
        if not hits:
            continue
        match, garment = max(hits, key=lambda hit: hit[0].end())  # "turtleneck sweater"는 뒤쪽 낱말이 옷 이름
        if garment.label in seen:
            continue
        seen.add(garment.label)
        words = [w for w in phrase[:match.start()].replace("short sleeve ", "short-sleeved ").split() if w in _KEEP]
        found.append((_ORDER[garment.zone], " ".join(words + [match.group(0)])))
    if any(order == 0 for order, _ in found):
        found = [item for item in found if item[0] == 0][:1]
    found.sort(key=lambda item: item[0])
    return " and ".join(text for _, text in found[:MAX_GARMENTS])


def outfit_phrases(looks: Sequence[str]) -> List[str]:
    """여자들의 생김새 문구를 받아 전체 문구에 넣을 구절을 만듭니다."""
    outfits = [text for text in map(short_outfit, looks) if text]
    return [f"{'another ' if i else ''}woman in {text}" for i, text in enumerate(outfits)]
