"""
plepa_engine.services.generation.qc_attempts
Auto-QC 재시도용 결정론적 시드 파생 및 시도별 결함 점수화·최선 시도 보존 헬퍼.
"""

from __future__ import annotations

import random
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Optional, Set

# 재시도 시드 간격: 포즈 결정론적 시드(~1.1e6) 대역과 겹치지 않도록 큰 소수 간격을 사용합니다.
RETRY_SEED_STRIDE = 1_000_000_007
SEED_MODULUS = 2**63 - 1
# 재생성 회차당 시도 대역 폭: 회차 r의 시도 a는 (r * ROUND_ATTEMPT_SPAN + a)번째 간격을 사용해 회차 간 시드가 겹치지 않습니다.
ROUND_ATTEMPT_SPAN = 1000

# 옷 색이 설정과 다를 때 다시 뽑는 최대 횟수 (Auto-QC 최대 재시도 횟수 안에서만 적용)
MAX_CONTENT_RETRIES = 2
CONTENT_MISMATCH_PREFIX = "그림 내용 불일치"

# 결함 심각도 순위 (높을수록 양호). qa_validator 판정 순서상 뒤 단계에서 실패할수록 앞 검사는 통과한 것입니다.
QC_PASS_SCORE = 100
_FAIL_SCORE_RULES = (
    (CONTENT_MISMATCH_PREFIX, 80),  # 다른 검사는 모두 통과한 상태
    ("증발", 0),           # 피사체 증발/구도 붕괴: 사용 불가
    ("손 증식", 50),
    ("화각 드리프트", 40),
    ("얼굴", 30),
    ("머리", 20),
    ("성기 미탐지", 15),
    ("인원", 10),
    ("색감", 5),
    ("블러", 5),
    ("미적", 5),
)


def derive_retry_seed(base_seed: int, attempt: int) -> int:
    """기준 시드와 시도 번호로 재현 가능한 재시도 시드를 산출합니다 (attempt 0 = 기준 시드)."""
    if attempt <= 0:
        return int(base_seed)
    derived = (int(base_seed) + attempt * RETRY_SEED_STRIDE) % SEED_MODULUS
    return derived or 1


def derive_round_seed(base_seed: int, regen_round: int) -> int:
    """QC 불량 재생성 회차별 기준 시드 (회차 0 = 원래 시드, 이후 재시도는 이 값을 기준으로 파생)."""
    if regen_round <= 0:
        return int(base_seed)
    return derive_retry_seed(base_seed, regen_round * ROUND_ATTEMPT_SPAN)


def resolve_regen_round(code_key: str, prev_rounds: Dict[str, int], qc_failed: Set[str], params: Any) -> int:
    """이전 QC 불량으로 재생성되는 포즈면 직전 회차 + 1, 아니면 직전 회차를 유지합니다."""
    prev = max(0, int(prev_rounds.get(code_key, 0) or 0))
    if getattr(params, "retry_qc_failed", False) and code_key in qc_failed:
        return prev + 1
    return prev


def apply_regen_round(seed: int, regen_round: int, prev_round: int, *, reused: bool) -> int:
    """회차를 시드에 반영합니다. 재사용 시드에는 이전 회차가 이미 들어 있으므로 이번에 늘어난 회차만 더합니다."""
    return derive_round_seed(seed, regen_round - prev_round if reused else regen_round)


def read_workflow_seed(workflow: Dict[str, Any]) -> Optional[int]:
    """워크플로우 그래프에서 첫 번째 seed/noise_seed 값을 읽습니다."""
    for node_data in workflow.values():
        if isinstance(node_data, dict) and isinstance(node_data.get("inputs"), dict):
            inp = node_data["inputs"]
            for key in ("seed", "noise_seed"):
                if isinstance(inp.get(key), int):
                    return inp[key]
    return None


def resolve_base_seed(target_seed: Any, workflow: Dict[str, Any]) -> int:
    """재시도 시드 파생의 기준이 될 시드 (target.seed > 워크플로우 seed > 난수)."""
    if isinstance(target_seed, int) and target_seed >= 0:
        return target_seed
    wf_seed = read_workflow_seed(workflow)
    if wf_seed is not None and wf_seed >= 0:
        return wf_seed
    return random.randint(1, 2**63 - 1)


def score_qc_result(fail_reason: Optional[str]) -> int:
    """QC 판정 결과를 비교 가능한 점수로 환산합니다 (통과 100, 알 수 없는 사유 0)."""
    if not fail_reason:
        return QC_PASS_SCORE
    for keyword, score in _FAIL_SCORE_RULES:
        if keyword in fail_reason:
            return score
    return 0


@dataclass
class BestAttempt:
    score: int
    attempt: int
    seed: Optional[int]
    reason: Optional[str]


def best_attempt_path(out_path: Path) -> Path:
    """최선 시도 임시 보관 경로 (.webp 확장자를 쓰지 않아 갤러리 스캔에 잡히지 않음)."""
    return out_path.with_name(f".{out_path.name}.qcbest.tmp")


def remember_if_better(
    best: Optional[BestAttempt],
    *,
    out_path: Path,
    attempt: int,
    seed: Optional[int],
    reason: Optional[str],
) -> Optional[BestAttempt]:
    """현재 시도가 기존 최선보다 엄격히 좋으면 이미지를 임시 보관하고 새 기록을 반환합니다."""
    score = score_qc_result(reason)
    if best is not None and score <= best.score:
        return best
    if not out_path.is_file():
        return best
    shutil.copy2(out_path, best_attempt_path(out_path))
    return BestAttempt(score=score, attempt=attempt, seed=seed, reason=reason)
