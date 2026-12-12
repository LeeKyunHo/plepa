"""
plepa_engine.services.generation.manifest
배치 실행 매니페스트(`_batch_manifest.json`) 시드/QC 상태 로드 및 원자적 증분 저장 헬퍼.
"""

from __future__ import annotations

import json
import logging
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Set, Tuple

from plepa_engine.models import CharacterConfig, GenerationResult

# 검사 오류로 미검사가 된 기록의 사유 접두어 (Auto-QC 꺼짐·기록 없는 보존 파일과 구분)
QC_CHECK_FAILED_PREFIX = "QC 검사 실패:"

logger = logging.getLogger(__name__)


def load_manifest_state(output_dir: Path) -> Tuple[Dict[str, Any], Set[str]]:
    """기존 `_batch_manifest.json`에서 포즈 코드별 골든 시드와 QC 실패 이력 집합을 로드합니다."""
    existing_manifest_seeds: Dict[str, Any] = {}
    existing_manifest_qc_failed: Set[str] = set()
    manifest_file = output_dir / "_batch_manifest.json"
    if not manifest_file.exists():
        return existing_manifest_seeds, existing_manifest_qc_failed

    try:
        with open(manifest_file, "r", encoding="utf-8") as mf:
            m_data = json.load(mf)
        for itm in m_data.get("items", []):
            c_str = str(itm.get("code", "")).strip()
            if not c_str:
                continue
            if itm.get("seed") is not None:
                existing_manifest_seeds[c_str] = itm["seed"]
            # qc_regen_hold: 재검사에서 처음 불량이 확인된 보존 파일 — 사용자 이미지를 자동으로 덮어쓰지 않습니다.
            if itm.get("qc_passed") is False and not itm.get("qc_regen_hold"):
                existing_manifest_qc_failed.add(c_str)
    except Exception:
        pass
    return existing_manifest_seeds, existing_manifest_qc_failed


def load_manifest_unchecked(output_dir: Path) -> Set[str]:
    """기존 `_batch_manifest.json`에서 QC를 끝내지 못한(qc_passed=null) 포즈 코드를 로드합니다."""
    manifest_file = output_dir / "_batch_manifest.json"
    if not manifest_file.exists():
        return set()
    try:
        items = json.loads(manifest_file.read_text(encoding="utf-8")).get("items", [])
        return {str(i.get("code", "")).strip() for i in items if i.get("qc_passed", True) is None} - {""}
    except Exception as exc:
        logger.warning("미검사 기록 로드 실패 (%s): %s", manifest_file, exc)
        return set()


def _recheck_fields(prior: Dict[str, Any], result: GenerationResult) -> Dict[str, Any]:
    """보존 파일 재검사 결과를 기록 필드로 변환합니다. 이번에도 검사하지 못했으면 이전 기록을 그대로 둡니다."""
    if not result.qc_rechecked or result.qc_passed is None:
        return {}
    fields: Dict[str, Any] = {"qc_passed": result.qc_passed, "qc_reason": result.qc_reason, "qc_warnings": result.qc_warnings}
    # Auto-QC를 켜고 만든 이미지만 다음 실행의 자동 재생성 대상이 됩니다.
    if result.qc_passed is False and not str(prior.get("qc_reason") or "").startswith(QC_CHECK_FAILED_PREFIX):
        fields["qc_regen_hold"] = True
    return fields


def load_manifest_regen_rounds(output_dir: Path) -> Dict[str, int]:
    """기존 `_batch_manifest.json`에서 포즈 코드별 QC 불량 재생성 회차를 로드합니다 (미기록 시 0)."""
    rounds: Dict[str, int] = {}
    manifest_file = output_dir / "_batch_manifest.json"
    if not manifest_file.exists():
        return rounds
    try:
        with open(manifest_file, "r", encoding="utf-8") as mf:
            m_data = json.load(mf)
        for itm in m_data.get("items", []):
            c_str = str(itm.get("code", "")).strip()
            if c_str:
                rounds[c_str] = max(0, int(itm.get("regen_round") or 0))
    except Exception:
        pass
    return rounds


def _merge_without_new_image(prior: Dict[str, Any], result: GenerationResult, is_skipped: bool) -> Dict[str, Any]:
    """새 이미지가 만들어지지 않은 실행(보존·생성 실패)은 기존 이미지의 시드·QC·회차 기록을 유지합니다."""
    if is_skipped:
        return {**prior, "success": True, "skipped": True, "error_message": None, **_recheck_fields(prior, result)}
    return {
        **prior, "success": False, "skipped": False,
        "duration_sec": round(result.duration_sec, 2), "error_message": result.error_message,
    }


def save_batch_manifest_atomic(
    output_dir: Path,
    char: CharacterConfig,
    roster: str,
    params: Any,
    results: List[GenerationResult],
) -> None:
    """배치 실행 기록을 `_batch_manifest.json`에 원자적으로 병합·저장합니다."""
    if not results or getattr(params, "dry_run", False):
        return

    manifest_path = output_dir / "_batch_manifest.json"
    temp_path = output_dir / f"_batch_manifest_{uuid.uuid4().hex[:6]}.tmp.json"

    existing_items: Dict[str, Dict[str, Any]] = {}
    if manifest_path.exists():
        try:
            with open(manifest_path, "r", encoding="utf-8") as f:
                old_data = json.load(f)
            for item in old_data.get("items", []):
                if "code" in item:
                    existing_items[str(item["code"]).strip()] = item
        except Exception as exc:
            logger.warning("기존 배치 매니페스트 로드 실패 (%s): %s", manifest_path, exc)

    for r in results:
        t = r.target
        code_key = str(t.code).strip()
        is_skipped = getattr(r, "skipped", False)
        prior = existing_items.get(code_key)
        if prior is not None and (is_skipped or not r.success):
            existing_items[code_key] = _merge_without_new_image(prior, r, is_skipped)
            continue
        existing_items[code_key] = {
            "code": t.code,
            "label": t.label,
            "section": t.section,
            "output_filename": getattr(t, "output_filename", ""),
            "success": r.success,
            "skipped": is_skipped,
            "duration_sec": round(r.duration_sec, 2),
            "error_message": r.error_message,
            "assembled_prompt": getattr(t, "assembled_prompt", ""),
            "seed": None if is_skipped else getattr(t, "seed", None),  # 보존 파일의 실제 시드는 알 수 없음
            # 이전 기록이 없는 보존 파일은 검사한 적이 없으므로 합격으로 적지 않습니다.
            "qc_passed": None if is_skipped else getattr(r, "qc_passed", True),
            "qc_reason": "기존 파일 보존(검사 기록 없음)" if is_skipped else getattr(r, "qc_reason", None),
            "qc_warnings": None if is_skipped else getattr(r, "qc_warnings", None),
            "retries": getattr(r, "retries", 0),
            "regen_round": getattr(t, "regen_round", 0),
            "controlnets": getattr(t, "controlnets", None),
        }

    def _sort_key(k: str) -> Tuple[int, int, str]:
        try:
            return (0, int(k), "")
        except ValueError:
            return (1, 0, k)

    items = [existing_items[c] for c in sorted(existing_items.keys(), key=_sort_key)]
    data = {
        "prefix": char.prefix,
        "character_name": char.name,
        "roster": roster,
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "engine": params.engine,
        "checkpoint": getattr(params, "ckpt", None) or getattr(params, "sdxl_ckpt", None) or "default",
        "total_count": len(items),
        "success_count": sum(1 for item in items if item.get("success")),
        "failed_count": sum(1 for item in items if not item.get("success")),
        "qc_defect_count": sum(1 for item in items if item.get("qc_passed", True) is False),
        "qc_warning_count": sum(1 for item in items if item.get("qc_warnings")),
        "qc_unchecked_count": sum(1 for item in items if item.get("qc_passed", True) is None),
        "items": items,
    }

    try:
        output_dir.mkdir(parents=True, exist_ok=True)
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        temp_path.replace(manifest_path)
    except Exception as e:
        if temp_path.exists():
            try:
                temp_path.unlink()
            except Exception:
                pass
        print(f"  [경고] 배치 매니페스트 저장 실패: {e}")
