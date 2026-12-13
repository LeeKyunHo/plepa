"""
plepa_engine.qa_hair_color
다인 머리 크롭 장면 전용 머리색 검사.

캐릭터 설정의 face_and_hair 문구에서 기대 머리색 부류(밝은 머리 / 어두운 머리)를 읽고,
생성 이미지의 각 머리 박스 정수리 띠에서 잰 색과 비교합니다.
- 밝기: 정수리 띠 픽셀 L(CIELAB) 하위 25% 값. 밝은 조명의 흑발은 남색으로 떠서 중앙값으로는 구분되지 않습니다.
- 색상 이탈: 밝은 머리인데 채도가 있고 색상각이 분홍·주황 쪽이면 다른 색 머리가 번진 것으로 봅니다.

측정으로 검증한 색은 은발·백발(밝음)과 흑발(어두움)뿐입니다. 금발·갈색·분홍처럼 그 밖의 색 단어가
하나라도 있으면 기대값을 만들지 않고 검사를 건너뜁니다.
"""

from __future__ import annotations

import math
import re
from typing import Any, List, Optional, Sequence, Tuple

import numpy as np

LIGHT_WORDS = frozenset({"silver", "platinum", "white", "silvery"})
DARK_WORDS = frozenset({"black", "raven", "jet-black", "ebony"})
OTHER_COLOR_WORDS = frozenset({
    "blonde", "blond", "golden", "gold", "brown", "brunette", "chestnut", "auburn", "red", "ginger",
    "copper", "crimson", "pink", "orange", "blue", "navy", "teal", "cyan", "aqua", "green", "purple",
    "violet", "lavender", "lilac", "grey", "gray", "ash", "multicolored", "gradient", "streaked",
    "two-tone", "colored", "highlights",
})
_HAIR_PHRASE_RE = re.compile(
    r"([a-z\- ]+?)\s+hair\b(?!\s*(?:ribbon|clip|tie|band|pin|ornament|accessor|ring|bow|flower))"
)

DARK_LIGHT_P25 = 40.0  # 정수리 띠 L 하위 25% 값이 이 값 이상이면 밝은 머리
OFFHUE_MIN_CHROMA = 20.0
OFFHUE_HUE_RANGE = (60.0, 300.0)  # 이 범위를 벗어난 색상각(분홍·빨강·주황)은 색상 이탈
MIN_CROWN_PIXELS = 50
FACE_MASK_CONF = 0.5


def hair_class_from_desc(desc: str) -> Optional[str]:
    """face_and_hair 문구에서 머리색 부류('light'/'dark')를 읽습니다. 애매하면 None."""
    words: set = set()
    for phrase in _HAIR_PHRASE_RE.findall((desc or "").lower()):
        words.update(phrase.split())
    if words & OTHER_COLOR_WORDS:
        return None
    light, dark = bool(words & LIGHT_WORDS), bool(words & DARK_WORDS)
    if light == dark:
        return None
    return "light" if light else "dark"


def expected_hair_classes(descs: Sequence[str]) -> Optional[Tuple[str, ...]]:
    """캐릭터별 기대 머리색 부류. 하나라도 애매하면 None(검사 생략)."""
    classes = tuple(hair_class_from_desc(d) for d in descs)
    if not classes or any(c is None for c in classes):
        return None
    return classes  # type: ignore[return-value]


def _srgb_to_lab(rgb: np.ndarray) -> np.ndarray:
    """(N,3) uint8 sRGB → (N,3) CIELAB (D65, 2°)."""
    c = rgb.astype(np.float64) / 255.0
    c = np.where(c > 0.04045, ((c + 0.055) / 1.055) ** 2.4, c / 12.92)
    m = np.array([[0.412453, 0.357580, 0.180423], [0.212671, 0.715160, 0.072169], [0.019334, 0.119193, 0.950227]])
    xyz = c @ m.T / np.array([0.95047, 1.0, 1.08883])
    f = np.where(xyz > 0.008856, np.cbrt(xyz), 7.787 * xyz + 16.0 / 116.0)
    L = np.where(xyz[:, 1] > 0.008856, 116.0 * np.cbrt(xyz[:, 1]) - 16.0, 903.3 * xyz[:, 1])
    return np.stack([L, 500.0 * (f[:, 0] - f[:, 1]), 200.0 * (f[:, 1] - f[:, 2])], axis=1)


def measure_crown(arr: np.ndarray, box: Sequence[float], face_boxes: Sequence[Sequence[float]]) -> Optional[dict]:
    """머리 박스 위 5~35%, 가운데 50% 띠에서 얼굴 박스를 뺀 픽셀의 L 하위 25%·채도·색상각."""
    x0, y0, x1, y1 = (int(v) for v in box)
    w, h = x1 - x0, y1 - y0
    mask = np.zeros(arr.shape[:2], bool)
    mask[y0 + int(0.05 * h): y0 + int(0.35 * h), x0 + int(0.25 * w): x1 - int(0.25 * w)] = True
    for fx0, fy0, fx1, fy1 in ((int(v) for v in f) for f in face_boxes):
        mask[fy0:fy1, fx0:fx1] = False
    px = arr[mask]
    if len(px) < MIN_CROWN_PIXELS:
        return None
    lab = _srgb_to_lab(px)
    _L, a, b = np.median(lab, axis=0)
    return {
        "p25": round(float(np.percentile(lab[:, 0], 25)), 1),
        "chroma": round(math.hypot(a, b), 1),
        "hue": round(math.degrees(math.atan2(b, a)) % 360.0, 1),
    }


def classify_crown(col: dict) -> str:
    """측정값을 'light' / 'dark' / 'offhue'로 분류합니다."""
    if col["p25"] < DARK_LIGHT_P25:
        return "dark"
    lo, hi = OFFHUE_HUE_RANGE
    if col["chroma"] > OFFHUE_MIN_CHROMA and not (lo <= col["hue"] <= hi):
        return "offhue"
    return "light"


def check_hair_colors(
    img: Any,
    head_boxes: Sequence[Sequence[float]],
    face_boxes: Sequence[Sequence[float]],
    expected: Sequence[str],
) -> Tuple[List[str], Optional[str]]:
    """머리 박스들의 머리색 부류와 불량 사유(없으면 None)를 돌려줍니다."""
    arr = np.asarray(img.convert("RGB"))
    classes = [classify_crown(c) for c in (measure_crown(arr, b, face_boxes) for b in head_boxes) if c]
    if "offhue" in classes:
        return classes, "다인 씬 머리색 이탈 감지 (분홍·주황 계열 머리)"
    for kind, label in (("light", "밝은"), ("dark", "어두운")):
        got, want = classes.count(kind), list(expected).count(kind)
        if got > want:
            return classes, f"다인 씬 머리색 불일치 감지 ({label} 머리: {got}개 > {want}개)"
    return classes, None
