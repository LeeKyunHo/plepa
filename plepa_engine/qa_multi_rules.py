"""
plepa_engine.qa_multi_rules
다인 구도 전용 Auto-QC 추가 규칙.

프롬프트가 특정 인물(예: 남캐)의 머리를 화면 밖으로 자르라고 지시한 다인 장면에서는,
보여야 할 머리·얼굴 수가 캐릭터 수(expected_girls)와 같아야 합니다. 그보다 많으면
추가 인물·기생 머리·분열된 인물이 생긴 것입니다.
호출부의 allow_partner_head 설정과 관계없이 프롬프트 지시를 기준으로 판정합니다.

단, 잘린 머리의 턱·입만 화면 위 가장자리에 걸친 것은 허용 구도입니다. 이런 검출은 위 가장자리에
붙은 얇은 박스로 나오므로, 머리·얼굴 수가 캐릭터 수를 넘을 때 넘는 개수만큼만 세지 않습니다.

같은 장면에서 남은 머리는 모두 캐릭터 머리이므로, 가장 작은 머리가 가장 큰 머리보다 지나치게 작으면
캐릭터 하나가 축소되어 그려진 것으로 봅니다(위 가장자리에 걸친 머리는 잘려서 작으므로 비교에서 제외).
캐릭터 머리색 설명이 주어지면 남은 머리들의 머리색 부류도 비교합니다(qa_hair_color).
"""

from __future__ import annotations

import re
import logging
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from plepa_engine.qa_hair_color import FACE_MASK_CONF, check_hair_colors, expected_hair_classes

_OFFSCREEN_HEAD_RE = re.compile(
    r"\b(?:head|face)\s+(?:out\s+of\s+(?:the\s+)?(?:frame|view|shot)|cropped|cut\s+off|off[\s-]?screen)\b"
    r"|\bhead\s+(?:is\s+)?(?:cropped|cut)\s+(?:above|at|by)\b",
    flags=re.IGNORECASE,
)
# 잘린 머리 판정: 박스 위쪽이 화면 높이의 2% 이내에서 시작하고, 박스 높이가 화면 높이의 20% 이하
TOP_EDGE_RATIO = 0.02
SLIVER_MAX_HEIGHT_RATIO = 0.20
FACE_MIN_CONF = 0.65  # qa_checks.check_face_count와 같은 기준
# 캐릭터 축소 판정: 위 가장자리에 걸치지 않은 머리 중 (가장 작은 높이 / 가장 큰 높이)가 이 값 미만이면 불량
HEAD_SIZE_MIN_RATIO = 0.55

Detection = Tuple[Sequence[float], Any, float]
logger = logging.getLogger(__name__)


def prompt_crops_partner_head(prompt: str) -> bool:
    """프롬프트에 인물 머리를 화면 밖으로 자르라는 지시가 있는지 확인합니다."""
    return bool(_OFFSCREEN_HEAD_RE.search(prompt or ""))


def is_cropped_top_sliver(box: Sequence[float], img_height: int) -> bool:
    """검출 박스가 화면 위 가장자리에 붙은 얇은 박스(잘린 머리의 턱·입)인지 판정합니다."""
    _x0, y0, _x1, y1 = box
    return y0 <= img_height * TOP_EDGE_RATIO and (y1 - y0) <= img_height * SLIVER_MAX_HEIGHT_RATIO


def drop_excess_top_slivers(
    dets: List[Detection], img_height: int, expected: int, min_conf: float
) -> Tuple[List[Detection], int]:
    """유효 검출 수가 expected를 넘으면, 넘는 개수까지만 위 가장자리 얇은 박스를 (얇은 순으로) 뺍니다."""
    valid = [d for d in dets if d[2] >= min_conf]
    excess = len(valid) - expected
    if excess <= 0:
        return list(dets), 0
    slivers = sorted((d for d in valid if is_cropped_top_sliver(d[0], img_height)), key=lambda d: d[0][3] - d[0][1])
    drop_ids = {id(d) for d in slivers[:excess]}
    return [d for d in dets if id(d) not in drop_ids], len(drop_ids)


def head_size_ratio(dets: List[Detection], img_height: int, min_conf: float) -> Optional[float]:
    """위 가장자리에 걸치지 않은 유효 머리 박스들의 (가장 작은 높이 / 가장 큰 높이). 2개 미만이면 None."""
    heights = [d[0][3] - d[0][1] for d in dets if d[2] >= min_conf and d[0][1] > img_height * TOP_EDGE_RATIO]
    if len(heights) < 2 or max(heights) <= 0:
        return None
    return round(min(heights) / max(heights), 3)


def _record_hair_check(img: Any, heads: List[Detection], faces: list, expected: Sequence[str], head_conf: float, metrics: Dict[str, Any]) -> None:
    """위 가장자리 잘린 머리를 뺀 유효 머리들의 머리색을 재서 metrics에 기록합니다. 측정 오류는 검사 생략으로 둡니다."""
    height = img.size[1]
    head_boxes = [d[0] for d in heads if d[2] >= head_conf and not is_cropped_top_sliver(d[0], height)]
    face_boxes = [f[0] for f in faces if f[2] >= FACE_MASK_CONF]
    try:
        metrics["hair_classes"], metrics["hair_color_error"] = check_hair_colors(img, head_boxes, face_boxes, expected)
    except Exception as exc:  # 머리색 측정 실패가 다른 검사 결과를 미검사로 만들지 않게 합니다
        logger.warning("[Auto-QC 머리색 검사 생략] %s", exc)
        metrics["hair_check_skipped"] = str(exc) or type(exc).__name__


def crop_aware_detectors(
    detect_heads_fn: Callable[..., list],
    detect_faces_fn: Callable[..., list],
    *,
    p_text: str,
    expected_girls: int,
    img_height: int,
    head_conf: float,
    metrics: Dict[str, Any],
    hair_descs: Sequence[str] = (),
) -> Tuple[Callable[..., list], Callable[..., list]]:
    """머리 크롭 지시 다인 장면이면 잘린 머리 박스를 빼는 검출 함수로 감싸고, 아니면 그대로 돌려줍니다.

    hair_descs(캐릭터별 face_and_hair)가 캐릭터 수와 같고 색을 모두 읽을 수 있으면 얼굴 검출 뒤 머리색도 잽니다.
    """
    if expected_girls < 2 or not prompt_crops_partner_head(p_text):
        return detect_heads_fn, detect_faces_fn
    expected_hair = expected_hair_classes(hair_descs) if len(hair_descs) == expected_girls else None
    kept_heads: List[Detection] = []

    def _wrap(fn: Callable[..., list], min_conf: float, key: str) -> Callable[..., list]:
        def wrapped(img: Any) -> list:
            raw = list(fn(img))
            kept, dropped = drop_excess_top_slivers(raw, img_height, expected_girls, min_conf)
            metrics[key] = dropped
            if key == "cropped_top_heads":
                metrics["head_size_ratio"] = head_size_ratio(kept, img_height, min_conf)
                kept_heads[:] = kept
            elif expected_hair is not None:
                _record_hair_check(img, kept_heads, raw, expected_hair, head_conf, metrics)
            return kept
        return wrapped

    return _wrap(detect_heads_fn, head_conf, "cropped_top_heads"), _wrap(detect_faces_fn, FACE_MIN_CONF, "cropped_top_faces")


def check_offscreen_head_scene(p_text: str, metrics: Dict[str, Any], expected_girls: int) -> Optional[str]:
    """머리 크롭 지시가 있는 다인 장면에서 머리·얼굴 수가 캐릭터 수를 넘으면 불량 사유를 반환합니다."""
    if expected_girls < 2 or not prompt_crops_partner_head(p_text):
        return None
    heads = int(metrics.get("heads", 0) or 0)
    faces = int(metrics.get("faces", 0) or 0)
    if heads > expected_girls:
        return f"다인 씬 화면 밖 지시 인물의 머리 노출 또는 추가 머리 감지 (머리: {heads}개 > {expected_girls}개)"
    if faces > expected_girls:
        return f"다인 씬 화면 밖 지시 인물의 얼굴 노출 또는 추가 얼굴 감지 (얼굴: {faces}개 > {expected_girls}개)"
    ratio = metrics.get("head_size_ratio")
    if ratio is not None and ratio < HEAD_SIZE_MIN_RATIO:
        return f"다인 씬 캐릭터 크기 불균형 감지 (머리 크기 비율: {ratio:.2f} < {HEAD_SIZE_MIN_RATIO:.2f})"
    return metrics.get("hair_color_error")
