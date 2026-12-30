"""
plepa_engine.qa_props
태그 모델이 읽은 결과로 '들어야 할 소품을 들었는지'와 '시키지 않은 것이 나왔는지'를 보는 경고 규칙.

최종 합격/불량에는 관여하지 않고, 자동 검사를 켜면 다시 뽑는 사유로만 씁니다. 기준값은 docs/애니마/자동_검사_가이드.md의 측정 결과로 정했습니다.
"""

from __future__ import annotations

import re
from typing import Dict, List, NamedTuple, Tuple

HELD_BELOW = 0.10      # 드는 자세 태그가 모두 이보다 낮으면 '들고 있지 않음'
SEEN_BELOW = 0.20      # 소품 태그가 모두 이보다 낮으면 '안 보임'
UNASKED_ABOVE = 0.60   # 시키지 않은 것이 이 값 이상이면 경고


class Prop(NamedTuple):
    label: str
    pattern: str
    seen: Tuple[str, ...]
    held: Tuple[str, ...]


PROPS: Tuple[Prop, ...] = (
    Prop("잔", r"\b(mug|tankard|teacup|cup|whiskey glass|wine glass)\b", ("cup", "mug", "beer_mug", "teacup", "drinking_glass", "wine_glass"), ("holding_cup", "holding")),
    Prop("우산", r"\bumbrella\b", ("umbrella",), ("holding_umbrella", "holding")),
    Prop("전화기", r"\b(smartphone|phone)\b", ("phone", "smartphone", "cellphone"), ("holding_phone", "talking_on_phone", "holding")),
    Prop("등불", r"\blantern\b", ("lantern", "paper_lantern"), ("holding_lantern", "holding")),
    Prop("부채", r"\b(folding|hand) fan\b", ("hand_fan", "folding_fan"), ("holding_fan", "holding")),
    Prop("쿠션·베개", r"\b(cushion|pillow)\b", ("pillow", "cushion"), ("holding_pillow", "pillow_hug", "hugging_object")),
    Prop("검", r"\bsword\b", ("sword", "katana", "sheathed"), ("holding_sword", "holding_weapon", "holding", "planted_sword", "hand_on_hilt")),
    Prop("책", r"\bbook\b", ("book", "open_book"), ("holding_book", "holding")),
    Prop("꽃다발", r"\bbouquet\b", ("bouquet",), ("holding_bouquet", "holding")),
)
# 구절 안에 이런 말이 있어야 '손에 든다'로 봅니다. 배경의 등불, 장식용 검은 제외됩니다.
_IN_HAND = re.compile(r"\b(hold(s|ing)?|gripping|hands? (around|on|gripping)|arms around|hands resting on)\b")

# (경고 이름, 감지 태그, 이 말이 문구에 있으면 시킨 것)
UNASKED: Tuple[Tuple[str, Tuple[str, ...], str], ...] = (
    ("뒤태가 강조됨", ("ass", "ass_focus"), r"\bass\b|\bbutt\b|from behind|back view|\bback to viewer\b"),
    ("일본도로 보임", ("katana",), r"\bkatana\b|japanese"),
    ("하이힐을 신음", ("high_heels", "stiletto_heels"), r"(?<!own )\bheels?\b|\bpumps\b|\bshoes\b"),
    ("무릎을 꿇음", ("kneeling",), r"\bkneel|\bseiza\b|knees on"),
    ("속옷이 보임", ("panties", "underwear"), r"panties|underwear|lingerie|\bbra\b"),
    ("글자나 서명이 들어감", ("signature", "watermark", "artist_name", "speech_bubble"), r"signature|watermark|speech bubble"),
)


def _best(tags: Dict[str, float], names: Tuple[str, ...]) -> float:
    return max((tags.get(n, 0.0) for n in names), default=0.0)


def prop_warnings(tags: Dict[str, float], phrases: List[str]) -> List[str]:
    """문구가 손에 들라고 한 소품이 안 보이거나 손에 없으면 경고합니다."""
    warnings: List[str] = []
    for prop in PROPS:
        if not any(re.search(prop.pattern, p) and _IN_HAND.search(p) for p in phrases):
            continue
        if _best(tags, prop.seen) < SEEN_BELOW:
            warnings.append(f"소품: {prop.label} 안 보임")
        elif _best(tags, prop.held) < HELD_BELOW:
            warnings.append(f"소품: {prop.label}을(를) 들고 있지 않음")
    return warnings


def unasked_warnings(tags: Dict[str, float], phrases: List[str]) -> List[str]:
    """문구에 없는데 뚜렷하게 나온 것을 경고합니다."""
    text = ", ".join(phrases)
    return [
        f"예상 밖: {label}" for label, names, asked in UNASKED
        if _best(tags, names) >= UNASKED_ABOVE and not re.search(asked, text)
    ]
