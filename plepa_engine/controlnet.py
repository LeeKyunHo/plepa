"""
plepa_engine.controlnet
다인 포즈의 깊이 가이드 한 장에 대한 정보와 기록 형식. 가이드 준비는 anima_pairs.prepare_guides가 맡습니다.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Sequence


@dataclass(frozen=True)
class ResolvedControlNet:
    """워크플로우에 바로 넣을 수 있게 검증·업로드가 끝난 ControlNet 슬롯."""
    type: str
    image_name: str
    model: str
    is_union: bool
    union_type: str
    strength: float
    start_percent: float
    end_percent: float
    source: str = ""

    def to_manifest(self) -> Dict[str, Any]:
        """`_batch_manifest.json` 항목에 남길 요약 정보."""
        return {
            "type": self.type,
            "model": self.model,
            "image": Path(self.source).name if self.source else self.image_name,
            "strength": round(self.strength, 3),
            "start_percent": round(self.start_percent, 3),
            "end_percent": round(self.end_percent, 3),
            "is_union": self.is_union,
        }


def describe(resolved: Sequence[ResolvedControlNet]) -> str:
    """진행 로그용 짧은 표시 (예: ' [CN: openpose+depth]')."""
    return f" [CN: {'+'.join(cn.type for cn in resolved)}]" if resolved else ""
