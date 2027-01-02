"""
plepa_engine.censor.review_queue
Case A(단독 구제) 후보를 자동 채택하지 않고 검수 큐(메모리 리스트 및 JSONL)로 라우팅하는 유틸리티.
"""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

_ENV_REVIEW_ONLY = "PLEPA_CENSOR_CASE_A_REVIEW_ONLY"
_ENV_QUEUE_PATH = "PLEPA_CENSOR_REVIEW_QUEUE_PATH"
_FALSY_VALUES = frozenset({"0", "false", "off", "no"})


def is_case_a_review_only(override: Optional[bool] = None) -> bool:
    """Case A 후보를 자동 채택 대신 검수 큐로 보낼지 판정합니다. 기본값은 True입니다."""
    if override is not None:
        return bool(override)
    raw = os.environ.get(_ENV_REVIEW_ONLY)
    if raw is None or not raw.strip():
        return True
    return raw.strip().lower() not in _FALSY_VALUES


def build_case_a_queue_record(
    *,
    route: str,
    bbox: Sequence[int],
    label: str,
    conf_b: float,
    img_w: int,
    img_h: int,
    skin_ratio: float,
    pose_code: Any = None,
    roster: Optional[str] = None,
    image_path: Union[str, Path, None] = None,
) -> Dict[str, Any]:
    """Case A 검수 큐 JSONL에 기록할 표준 레코드를 생성합니다."""
    x1, y1, x2, y2 = [int(v) for v in bbox[:4]]
    bw = max(0, x2 - x1)
    bh = max(0, y2 - y1)
    img_area = max(1, int(img_w) * int(img_h))
    return {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "route": str(route),
        "bbox": [x1, y1, x2, y2],
        "label": str(label),
        "conf_b": round(float(conf_b), 6),
        "img_size": [int(img_w), int(img_h)],
        "area_ratio": round(float(bw * bh) / float(img_area), 6),
        "skin_ratio": round(float(skin_ratio), 6),
        "pose_code": None if pose_code is None else str(pose_code),
        "roster": roster,
        "image_path": None if image_path is None else str(image_path),
    }


def append_review_queue_entry(queue_path: Union[str, Path], entry: Dict[str, Any]) -> None:
    """검수 큐 JSONL 파일 끝에 레코드 1줄을 UTF-8로 추가합니다."""
    path = Path(queue_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    line = json.dumps(entry, ensure_ascii=False) + "\n"
    with path.open("a", encoding="utf-8") as fh:
        fh.write(line)


def record_case_a_review_item(
    entry: Dict[str, Any],
    review_sink: Optional[List[Dict[str, Any]]] = None,
    queue_path: Union[str, Path, None] = None,
) -> None:
    """검수 큐 레코드를 메모리 싱크 리스트 및/또는 JSONL 파일에 기록합니다."""
    if review_sink is not None:
        review_sink.append(entry)
    target = queue_path
    if target is None:
        env_path = os.environ.get(_ENV_QUEUE_PATH, "").strip()
        if env_path:
            target = Path(env_path)
    if target is not None:
        append_review_queue_entry(target, entry)
