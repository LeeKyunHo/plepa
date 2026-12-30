"""
plepa_engine.anima_profiles
애니마 체크포인트별 권장값. 모델을 바꾸면 샘플러, 품질 문구, LoRA 변환본이 함께 바뀌게 합니다.

표에 없는 모델은 DEFAULT(다크세레니티 기준)를 씁니다. 새 모델은 PROFILES에 한 줄 더합니다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Tuple

from plepa_engine.config import DEFAULT_ANIMA_CFG, DEFAULT_ANIMA_SAMPLER, DEFAULT_ANIMA_SCHEDULER, DEFAULT_ANIMA_STEPS

SUFFIX_29B = "_29b"
_IS_29B_RE = re.compile(r"(?:29b|2[._-]9_?b)", re.IGNORECASE)


@dataclass(frozen=True)
class AnimaProfile:
    steps: int = DEFAULT_ANIMA_STEPS
    cfg: float = DEFAULT_ANIMA_CFG
    sampler: str = DEFAULT_ANIMA_SAMPLER
    scheduler: str = DEFAULT_ANIMA_SCHEDULER
    positive: str = "masterpiece, best quality"
    # 다크세레니티는 짧은 네거티브에서 옷과 자세가 가장 안정적이었습니다(2026-12-29 비교).
    negative: str = "worst quality, low quality, blurry, jpeg artifacts, artist name, text, watermark"
    # 모든 그림에 기본으로 붙는 작가 태그. 프롬프트에 작가 태그가 이미 있으면 그쪽을 쓰고, `artist:none`이면 뺍니다.
    artists: str = ""
    # 젖은 듯한 피부 광택. 옷이 젖거나 비치지 않게 부정 문구와 짝으로 씁니다. `skin:none`이나 직접 적은 광택 문구가 있으면 뺍니다.
    skin: str = ""
    skin_negative: str = ""


DEFAULT = AnimaProfile()

# Nova Anime AL 배포 페이지의 권장 설정(2026-12-30). 스텝 20~30, CFG 4~6 가운데 기존 값과 같은 30, 4를 씁니다.
NOVA = AnimaProfile(
    sampler="euler_ancestral",
    scheduler="normal",
    positive=(
        "masterpiece, best quality, score_9, score_8, score_7, year 2025, newest, highres, absurdres, very aesthetic"
    ),
    negative=(
        "worst quality, low quality, early, old, score_1, score_2, score_3, cartoon, graphic, painting, crayon, "
        "graphite, abstract, glitch, deformed, mutated, ugly, disfigured, long body, bad hands, missing fingers, "
        "extra fingers, extra digits, fewer digits, cropped, very displeasing, artist name, blurry, jpeg artifacts, "
        "lowres, censor, text, watermark"
    ),
    artists="(@ratatatat74:0.9), (@marushin:0.95)",
    # tan과 함께 쓰면 진하게 타고, 더 강하게 하거나 반사광 문구를 넣으면 옷 위에도 반짝이는 점이 찍힙니다(2026-12-30 비교).
    skin="shiny skin, glistening skin, dewy skin",
    skin_negative="wet clothes, see-through, (shiny clothes:1.3), clothes highlights, rain, water drops",
)

PROFILES: Tuple[Tuple[str, AnimaProfile], ...] = (("novaanime", NOVA),)


def profile_for(ckpt_name: Any) -> AnimaProfile:
    low = str(ckpt_name or "").lower()
    return next((profile for key, profile in PROFILES if key in low), DEFAULT)


def matching_file(ckpt_name: Any, file_name: str) -> str:
    """2.9B 모델이면 LoRA·깊이 가이드의 변환본 이름을 돌려줍니다. 변환본은 scripts/convert_anima_29b.py로 만듭니다."""
    stem, dot, ext = file_name.rpartition(".")
    if not _IS_29B_RE.search(str(ckpt_name or "")) or not dot or stem.endswith(SUFFIX_29B):
        return file_name
    return f"{stem}{SUFFIX_29B}.{ext}"
