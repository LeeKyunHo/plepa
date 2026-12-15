"""
plepa_engine.pipeline.negative_base
3단계(NegativeBaseMutator): 기본 부정 프롬프트 로드, 테마/성인 씬 해제, [패치 SOLO] 및 [패치 2BOYS] 적용.
"""

from __future__ import annotations

import re

from plepa_engine.pipeline.assembly import (
    _select_active_signature_accessories,
    _strip_accessory_negative_conflicts,
)
from plepa_engine.pipeline.constants import (
    _STEAMY_H_NEG_UNLOCK_PATTERN,
    _STYLE_NEGATIVE_BALANCED_GUARD,
    _STYLE_NEGATIVE_GUARD,
    _is_outdoor_daylight_pose,
)
from plepa_engine.pipeline.context import PromptContext, PromptMutator
from plepa_engine.pipeline.pack_rules import is_custom_outfit_slot, pack_outfit_negative, pack_scene
from plepa_engine.pipeline.tags import _strip_tags_preserving_parens
from plepa_engine.prompt_builder import DEFAULT_SDXL_NEGATIVE

_THEME_NEG_STRIP_RE = re.compile(
    r",?\s*\b(bikini|micro bikini|string bikini|bikini top|bra only|exposed bra cup|exposed bra|see-through|"
    r"pantyshot|exposed panties|visible panties|corset|lace-up|apron|maid apron|frills|frilled skirt|"
    r"pleated skirt|garter straps|stockings|pantyhose|socks|thighhighs)\b",
    flags=re.IGNORECASE,
)

_ADULT_NEG_STRIP_RE = re.compile(
    r",?\s*\b(visible penis|large penis|erection|testicles|pantyshot|exposed panties|visible panties|see-through|"
    r"exposed buttocks|bare buttocks|bottomless|pantyless)\b",
    flags=re.IGNORECASE,
)

# 웨딩 등 테마 의상을 입힐 때 기본 캐주얼 의상 차단 문구(드레스 금지 등)가 드레스까지 막지 않도록 해제한다.
# 노출 차단 문구(see-through, exposed ..., cleavage)와 교복·속옷 차단은 그대로 둔다.
_WEDDING_NEG_STRIP_PATTERN = (
    r"(?<=[,(])\s*(?![^,():]*(?:see-through|exposed|lifted|school|maid|short|mini))"
    r"[^,():]*\b(?:dress|sleeves?|covered shoulders|shoulder straps|gloves|veil|train|"
    r"white (?:shirt|blouse|top|clothes))\b[^,():]*(?=[,:)]|$)"
)

_POSE_FURNITURE = ("sofa", "couch", "armchair", "chair", "bench", "desk", "table", "bookshelf")


def _strip_pose_furniture(neg: str, pose_tag: str) -> str:
    """포즈가 요구하는 가구(소파 휴식의 sofa 등)가 캐릭터 네거티브에 막히지 않도록 해제합니다."""
    wanted = [f for f in _POSE_FURNITURE if re.search(rf"\b{f}\b", pose_tag, flags=re.IGNORECASE)]
    if "sofa" in wanted or "couch" in wanted:
        wanted = sorted({*wanted, "sofa", "couch"})
    if not wanted:
        return neg
    return _strip_tags_preserving_parens(neg, r"(?<![a-z])(?<![a-z] )(?:" + "|".join(wanted) + r")(?=\s*[,:)]|$)")


class NegativeBaseMutator(PromptMutator):
    """3단계: 기본 부정 프롬프트 로드, 테마 의상 시 의상 차단 해제, [패치 SOLO] 및 [패치 2BOYS] 적용."""

    def mutate(self, ctx: PromptContext) -> None:
        neg = ctx.char.sdxl_negative.strip() if ctx.char.sdxl_negative else DEFAULT_SDXL_NEGATIVE
        char_neg = str(getattr(ctx.char, "character_negative", "") or "").strip()
        if char_neg:
            neg = f"{neg}, {char_neg}"
        outfit_neg = str(getattr(ctx.char, "outfit_negative", "") or "").strip()
        if outfit_neg and not ctx.nude and ctx.slot == "default":
            neg = f"{neg}, {outfit_neg}"

        slot_neg = pack_outfit_negative(ctx.char, ctx.pose, ctx.slot)
        if slot_neg and not ctx.nude:
            neg = f"{neg}, {slot_neg}"

        if ctx.slot != "default" and not (pack_scene(ctx.pose) is not None and is_custom_outfit_slot(ctx.slot)):
            neg = _THEME_NEG_STRIP_RE.sub("", neg)
            if ctx.slot == "wedding":
                neg = _strip_tags_preserving_parens(neg, _WEDDING_NEG_STRIP_PATTERN)
        neg = _strip_pose_furniture(neg, ctx.pose_tag)

        # 성인 인터랙티브 씬 또는 64번 이상의 씬에서는 파트너 노출 억제 태그 자동 정제 (바지 위 봉사 참사 방지)
        code_str = str(getattr(ctx.pose, "code", "")).strip()
        code_num = int(code_str) if code_str.isdigit() else 0
        is_adult_scene = (
            ctx.pose.section in ("h_scenes", "special_h", "scenes_otokonoko", "special_otokonoko", "special_female_h", "special_otokonoko_h")
            or code_num >= 64
        )
        if pack_scene(ctx.pose) is not None:
            is_adult_scene = pack_scene(ctx.pose) == "adult"
        if is_adult_scene or ctx.nude:
            neg = _ADULT_NEG_STRIP_RE.sub("", neg)

        if ctx.is_two_person:
            neg = re.sub(r",?\s*\b1boy\b", "", neg, flags=re.IGNORECASE)
            neg = re.sub(r",?\s*\bmale\b(?!\s+(?:face|partner|body|head|eyes|clothes|hair))", "", neg, flags=re.IGNORECASE)
            neg = re.sub(r",?\s*\bmasculine\b", "", neg, flags=re.IGNORECASE)
            neg = _strip_tags_preserving_parens(neg, r"(?<![a-z] )\bmultiple characters\b")

            # [패치 SOLO]
            solo_inhibit = "(solo:1.4), (single person:1.4), (one person:1.3)"
            if solo_inhibit not in neg:
                neg = f"{neg}, {solo_inhibit}"

            # [패치 2BOYS]
            multi_male_inhibit = (
                "((3boys, multiple boys, group sex, threesome, gangbang:1.35))"
                if ((ctx.char.gender or "").lower() == "otokonoko" or "2boys" in ctx.pose_tag.lower())
                else "((2boys, 3boys, multiple boys, multiple males, group sex, threesome, gangbang:1.35))"
            )
            if multi_male_inhibit not in neg:
                neg = f"{neg}, {multi_male_inhibit}"

        if not ctx.nude:
            pos_low = ctx.positive_prompt.lower()
            for acc in ("choker", "necklace"):
                if acc in pos_low:
                    neg = re.sub(rf",?\s*\(?\b{acc}\b(?::[0-9\.]+)?\)?", "", neg, flags=re.IGNORECASE)
        neg = _strip_accessory_negative_conflicts(neg, _select_active_signature_accessories(ctx))

        if "(photorealistic, realistic, 3d" not in neg:
            char_mult_guard = "" if ctx.is_two_person else "(multiple characters, character sheet, concept art, reference sheet, mannequin:1.3), "
            neg = f"(photorealistic, realistic, 3d, render, cgi:1.25), {char_mult_guard}{neg}"
        mode = (getattr(ctx, "style_mode", "legacy") or "legacy").strip().lower()
        if mode == "glossy":
            if _STYLE_NEGATIVE_GUARD not in neg:
                neg = f"{neg}, {_STYLE_NEGATIVE_GUARD}"
        elif mode == "balanced":
            if _STYLE_NEGATIVE_BALANCED_GUARD not in neg:
                neg = f"{neg}, {_STYLE_NEGATIVE_BALANCED_GUARD}"

        if ctx.is_steamy_h_scene:
            neg = _strip_tags_preserving_parens(neg, _STEAMY_H_NEG_UNLOCK_PATTERN)
            if not _is_outdoor_daylight_pose(ctx.pose_tag):
                neg = f"{neg}, (bright daylight, harsh studio lighting, fluorescent light, flat bright lighting, overexposed background:1.25)"

        ctx.negative_prompt = neg
