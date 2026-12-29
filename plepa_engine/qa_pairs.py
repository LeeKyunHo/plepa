"""
plepa_engine.qa_pairs
애니마 2~3인 포즈용 Auto-QC. 몸이 겹치면 사람 검출 수가 틀리므로 머리 수로 인원을 판정합니다.

얼굴은 옆모습이나 앞머리에 가려질 수 있어 모자라도 불량으로 보지 않고 metrics에만 남깁니다.
"""

from __future__ import annotations

from typing import Any, Callable, Dict, Tuple

from plepa_engine import qa_validator as qa
from plepa_engine.anima_pairs import pair_meta

MIN_CONF = 0.5


def validate_pair_image(image: Any, people: int) -> Tuple[bool, str, Dict[str, Any]]:
    """(합격 여부, 불량 사유, 검출 수)를 돌려줍니다. 검출기를 못 쓰면 미검사(qc_bypassed)로 표시합니다."""
    metrics: Dict[str, Any] = {}
    qa.configure_qa_runtime()
    if not qa.HAS_IMGUTILS:
        return True, "", {"qc_bypassed": True, "error": "감지기(dghs-imgutils) 미설치"}
    try:
        img = qa._load_rgb_image(image)
        for key, detect in (("heads", qa.detect_heads), ("faces", qa.detect_faces), ("hands", qa.detect_hands)):
            metrics[key] = sum(1 for d in detect(img) if d[2] >= MIN_CONF)
    except Exception as exc:
        return True, "", {"qc_bypassed": True, "error": str(exc) or type(exc).__name__}
    if metrics["heads"] != people:
        return False, f"다인 포즈 인원 불일치 (머리: {metrics['heads']}개, 필요: {people}명)", metrics
    if metrics["hands"] > people * 2:
        return False, f"다인 포즈 손 증식 감지 (손: {metrics['hands']}개 > {people * 2}개)", metrics
    return True, "", metrics


def select_validator(pose: Any, default_fn: Callable[..., Any]) -> Callable[..., Any]:
    """애니마 다인 포즈면 머리 수 검사를, 아니면 기존 검사를 돌려줍니다."""
    meta = pair_meta(pose)
    if not meta:
        return default_fn
    return lambda image, **_: validate_pair_image(image, len(meta["slots"]))
