"""
plepa_engine.services.generation.qc_runner
ComfyUI 생성 실행, Auto-QC 및 strict_censor_qc 재시도 루프, 최선 시도 보존·재검사 헬퍼.
"""

from __future__ import annotations

import copy
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

from plepa_engine.comfy_client import ComfyClientError, _atomic_replace_with_retry
from plepa_engine.face_mole import apply_face_mole
from plepa_engine.models import CharacterConfig, GenerationResult, PoseEntry
from plepa_engine.qa_pair_outfit import pair_outfit_warnings
from plepa_engine.qa_pairs import select_validator
from plepa_engine.qa_tags import find_tag_warnings, redo_warnings
from plepa_engine.services.generation.manifest import QC_CHECK_FAILED_PREFIX
from plepa_engine.services.generation.prepare import PoseWorkItem
from plepa_engine.services.generation.qc_attempts import (
    CONTENT_MISMATCH_PREFIX,
    MAX_CONTENT_RETRIES,
    BestAttempt,
    best_attempt_path,
    derive_retry_seed,
    remember_if_better,
    resolve_base_seed,
    score_qc_result,
)

QC_DISABLED_REASON = "Auto-QC 꺼짐"


def _build_qc_diagnostic_hint(fail_reason: str, qc_is_solo: bool) -> str:
    if "인원" in fail_reason or "머리" in fail_reason or "얼굴" in fail_reason:
        return (
            "단독 씬인데 제3자가 침범하고 있습니다. 프롬프트의 1girl/solo/partner 태그 충돌을 점검하세요."
            if qc_is_solo
            else "2인 씬에서 허용된 인원·머리·얼굴 상한을 초과했습니다. mob_tier/partner_pos 및 모브 얼굴 차단 네거티브를 점검하세요."
        )
    if "손 증식" in fail_reason or "손" in fail_reason:
        return "손이 비정상 증식하고 있습니다. 스킨십/손 태그 가중치를 낮추거나 Hand Detailer를 활성화하세요."
    if "화각 드리프트" in fail_reason:
        return "상반신 씬인데 전신 롱샷으로 이탈했습니다. 네거티브 (full body:1.4)를 점검하세요."
    return f"프롬프트 키워드 간의 충돌 가능성을 점검하세요: {fail_reason}"


def _validate_with_retry(validate_fn: Callable[..., Any], **kwargs: Any) -> Tuple[bool, str, Optional[str]]:
    """검사를 실행하고 (합격 여부, 불량 사유, 미검사 사유)를 반환합니다. 일시적 오류에 대비해 한 번 더 시도합니다."""
    error = ""
    for _ in range(2):
        try:
            passed, reason, metrics = validate_fn(**kwargs)
        except Exception as exc:
            error = str(exc) or type(exc).__name__
            continue
        if not (metrics or {}).get("qc_bypassed"):
            return passed, reason, None
        error = str(metrics.get("error") or "원인 미상")
    return True, "", f"{QC_CHECK_FAILED_PREFIX} {error}"


def _run_qc_checks_for_attempt(
    *,
    item: PoseWorkItem,
    char: CharacterConfig,
    actual_roster: str = "",
    should_censor: bool = False,
    is_char_otokonoko: bool = False,
    attempt: int,
    params: Any,
    validate_fn: Callable[..., Any],
    is_censor_req_fn: Optional[Callable[..., bool]] = None,
    quiet: bool,
) -> Tuple[Optional[str], Optional[str]]:
    """단일 생성 시도에 대해 Auto-QC 및 strict_censor_qc를 실행하고 (불량 사유, 미검사 사유)를 반환합니다."""
    pose: PoseEntry = item.pose
    pose_mob_tier = getattr(pose, "mob_tier", None)
    if pose_mob_tier == 0:
        qc_is_solo, qc_is_two_person, qc_is_offscreen = True, False, True
    elif pose_mob_tier in (1, 2, 3):
        qc_is_solo, qc_is_two_person, qc_is_offscreen = False, True, True
    else:
        qc_is_solo, qc_is_two_person, qc_is_offscreen = pose.is_solo_scene, pose.is_two_person, pose.is_offscreen_partner

    expected_girls = int(getattr(item, "expected_girls", 1) or 1)
    qc_prompt_raw = pose.get_prompt(getattr(char, "gender", "female")) if callable(getattr(pose, "get_prompt", None)) else (pose.prompt or "")
    qc_prompt = (item.target.assembled_prompt or qc_prompt_raw) if expected_girls >= 2 else qc_prompt_raw
    pose_partner_pos = (getattr(pose, "partner_pos", None) or "").strip().lower()
    pose_mob_shadow = bool(getattr(pose, "mob_shadow", False))
    qc_allow_partner_head = (
        pose_mob_tier == 2
        or (expected_girls >= 2 and pose_mob_tier == 3)
        or (qc_is_two_person and pose_partner_pos in ("behind", "above", "below", "side_kiss", "side_cuddle", "carry", "bury_chest", "between_thighs"))
    )
    is_kiss = "kiss" in qc_prompt.lower() or str(item.target.code) in ("060", "061", "019")
    qc_allow_partner_shadow_face = (pose_mob_shadow and pose_partner_pos == "side_cuddle") or (expected_girls >= 2)

    passed, fail_reason, unchecked_reason = _validate_with_retry(
        select_validator(pose, validate_fn),
        image=item.out_path,
        is_solo_scene=qc_is_solo,
        is_two_person=qc_is_two_person,
        is_offscreen_partner=qc_is_offscreen,
        is_kiss_scene=is_kiss,
        allow_partner_head=qc_allow_partner_head,
        allow_partner_shadow_face=qc_allow_partner_shadow_face,
        expected_girls=expected_girls,
        char_hair_descs=tuple(getattr(item, "char_hair_descs", ()) or ()),
        section=item.target.section,
        prompt=qc_prompt,
    )
    if unchecked_reason is not None:
        if not quiet:
            print(f" [❔ Auto-QC 미검사: {unchecked_reason}]", end="", flush=True)
        return None, unchecked_reason
    if not passed:
        if attempt + 1 >= params.prompt_alert_threshold and not quiet:
            guide_msg = _build_qc_diagnostic_hint(fail_reason, qc_is_solo)
            print(f"\n    🚨 [프롬프트 점검 경고] #{item.code} {pose.label} ({attempt+1}회 연속 결함!)\n       └─ 사유: {fail_reason}\n       └─ 진단 가이드: {guide_msg}", flush=True)
        if not quiet:
            tag = f"재시도 {attempt+1}/{params.max_retries}" if attempt < params.max_retries else "최대 재시도 초과"
            print(f" [Auto-QC 불량({tag}): {fail_reason}]" if attempt >= params.max_retries else f" [Auto-QC 불량: {fail_reason} -> {tag}]", end="", flush=True)
        return fail_reason, None

    if not quiet and attempt > 0:
        print(f" [Auto-QC 통과(재시도 {attempt}회)]", end="", flush=True)

    censor_needed = should_censor or (
        is_censor_req_fn(
            pose_code=item.code, pose=pose, is_nude=item.is_nude,
            file_path=item.out_path, roster=actual_roster, is_otokonoko=is_char_otokonoko,
        )
        if is_censor_req_fn else False
    )
    if getattr(params, "strict_censor_qc", False) and getattr(pose, "mob_tier", None) not in (0, 1, 2) and censor_needed:
        from plepa_engine.censor import POSE_SAFE_ANCHORS, detect_genitals, get_pose_category
        code_norm = str(item.target.code).strip()
        if get_pose_category(code_norm, roster=actual_roster) in POSE_SAFE_ANCHORS:
            c_targets = [t.strip() for t in params.censor_targets.split(",") if t.strip()]
            boxes = detect_genitals(str(item.out_path), targets=c_targets, pose_code=code_norm, roster=actual_roster)
            if not boxes:
                if not quiet:
                    msg = f"재시도 {attempt+1}/{params.max_retries}" if attempt < params.max_retries else "최대 재시도 초과"
                    print(f" [검열 QC 불량({msg}): 성기 미탐지]" if attempt >= params.max_retries else f" [검열 QC 불량: 성기 미탐지 -> {msg}]", end="", flush=True)
                return "필수 성인 씬 성기 미탐지(구도 불량)", None
    return None, None


def _collect_tag_warnings(item: PoseWorkItem, quiet: bool) -> Optional[List[str]]:
    """최종 저장된 이미지의 의상·구도 경고를 모읍니다. 합격 여부와 재시도에는 영향을 주지 않습니다."""
    is_two_person = bool(getattr(item.pose, "is_two_person", False)) or getattr(item.pose, "mob_tier", None) in (1, 2, 3)
    sec_low = str(getattr(item.target, "section", "") or "").strip().lower()
    skip_garments = bool(getattr(item, "is_nude", False)) or sec_low in {
        "h_scenes", "special_h", "special_female_h", "scenes_otokonoko", "special_otokonoko", "special_otokonoko_h", "adult", "bdsm",
    }
    item_regions = getattr(item, "pair_regions", ())
    warnings = find_tag_warnings(item.out_path, item.target.assembled_prompt, two_person=is_two_person, skip_garments=skip_garments or bool(item_regions))
    if warnings is not None:
        warnings = pair_outfit_warnings(item.out_path, () if skip_garments else item_regions) + warnings
    if warnings and not quiet:
        print(f" [👗 확인 필요: {' / '.join(warnings)}]", end="", flush=True)
    return warnings


def _content_mismatch_reason(item: PoseWorkItem, attempt: int, max_attempts: int, quiet: bool) -> Optional[str]:
    """옷 색, 소품이 다르거나 시키지 않은 것이 나오면 재시도 사유를 돌려줍니다."""
    if max_attempts <= 1:
        return None
    mismatches = redo_warnings(_collect_tag_warnings(item, quiet=True))
    if not mismatches:
        return None
    reason = f"{CONTENT_MISMATCH_PREFIX}: {' / '.join(mismatches)}"
    if not quiet and attempt < min(MAX_CONTENT_RETRIES, max_attempts - 1):
        print(f" [{reason} -> 다시 뽑기 {attempt+1}/{MAX_CONTENT_RETRIES}]", end="", flush=True)
    return reason


def recheck_preserved_item(
    *,
    item: PoseWorkItem,
    char: CharacterConfig,
    params: Any,
    validate_fn: Callable[..., Any],
    quiet: bool,
) -> GenerationResult:
    """보존한 미검사 이미지를 다시 만들지 않고 Auto-QC만 다시 실행합니다."""
    start = time.time()
    fail_reason, unchecked = _run_qc_checks_for_attempt(
        item=item, char=char, attempt=0, params=params, validate_fn=validate_fn, quiet=True,
    )
    if not quiet:
        verdict = f"미검사: {unchecked}" if unchecked else (f"불량: {fail_reason}" if fail_reason else "합격")
        print(f"   └─ [Auto-QC 재검사 {verdict}]", flush=True)
    return GenerationResult(
        target=item.target, success=True, image_path=item.out_path, duration_sec=time.time() - start,
        qc_passed=None if unchecked else (fail_reason is None), qc_reason=unchecked or fail_reason,
        skipped=True, qc_rechecked=True, qc_warnings=_collect_tag_warnings(item, quiet=True),
    )


def _clone_workflow_with_new_seed(workflow: Dict[str, Any], new_seed: int) -> Dict[str, Any]:
    cloned = copy.deepcopy(workflow)
    for node_data in cloned.values():
        if isinstance(node_data, dict) and "inputs" in node_data:
            inp = node_data["inputs"]
            if "seed" in inp:
                inp["seed"] = new_seed
            elif "noise_seed" in inp:
                inp["noise_seed"] = new_seed
    return cloned


def _restore_best_attempt_if_needed(
    item: PoseWorkItem,
    best: Optional[BestAttempt],
    final_qc_fail: Optional[str],
    unchecked: Optional[str],
    quiet: bool,
) -> Optional[str]:
    """모든 재시도 실패 시 점수가 가장 높은 시도를 원자적으로 복원하고 사유를 반환합니다."""
    backup = best_attempt_path(item.out_path)
    if (final_qc_fail is not None and unchecked is None) and best is not None and backup.is_file():
        if score_qc_result(final_qc_fail) < best.score:
            _atomic_replace_with_retry(backup, item.out_path)
            item.target.seed = best.seed
            final_qc_fail = best.reason
            if not quiet:
                print(f" [최선 시도 #{best.attempt+1} 복원]", end="")
    return final_qc_fail


def _apply_post_censor_if_needed(
    *,
    should_censor: bool,
    apply_censor_fn: Optional[Callable[..., bool]],
    item: PoseWorkItem,
    char: CharacterConfig,
    actual_roster: str,
    is_char_otokonoko: bool,
    params: Any,
    quiet: bool,
) -> None:
    if not should_censor or apply_censor_fn is None:
        return
    origin_path = item.sub_origin_dir / item.out_path.name
    try:
        applied = apply_censor_fn(
            origin_path, item.out_path, item.sub_origin_dir, params, item.pose.code, actual_roster,
            overwrite_origin=True, is_nude=item.is_nude, is_otokonoko=is_char_otokonoko,
        )
        if applied and not quiet:
            print(f" [검열본 적용: assets/{char.prefix}/{item.out_path.name} (원본: {char.prefix}_origin/)]", end="")
    except Exception as ce:
        if not quiet:
            print(f" [검열 실패: {ce}]", end="")


def execute_comfy_with_qc_and_censor(
    *,
    client: Any,
    item: PoseWorkItem,
    char: CharacterConfig,
    actual_roster: str = "",
    should_censor: bool = False,
    is_char_otokonoko: bool = False,
    params: Any,
    validate_fn: Callable[..., Any],
    is_censor_req_fn: Optional[Callable[..., bool]] = None,
    apply_censor_fn: Optional[Callable[..., bool]] = None,
    quiet: bool = False,
) -> GenerationResult:
    """실제 ComfyUI 워크플로우 실행, Auto-QC 리롤 루프(최선 시도 보존), 사후 검열 적용을 수행합니다."""
    item_start = time.time()
    try:
        max_attempts = (params.max_retries + 1) if params.auto_qc else 1
        current_wf = item.workflow
        final_qc_fail: Optional[str] = None
        unchecked: Optional[str] = None if params.auto_qc else QC_DISABLED_REASON
        attempt = 0
        base_seed = resolve_base_seed(item.target.seed, item.workflow)
        best: Optional[BestAttempt] = None

        try:
            for attempt in range(max_attempts):
                if attempt > 0:
                    new_seed = derive_retry_seed(base_seed, attempt)
                    item.target.seed = new_seed
                    current_wf = _clone_workflow_with_new_seed(item.workflow, new_seed)

                prefetched_id, item.prefetched_prompt_id = item.prefetched_prompt_id, None
                reuse = {"prompt_id": prefetched_id} if attempt == 0 and prefetched_id else {}
                client.generate_image(workflow=current_wf, output_path=item.out_path, **reuse)
                if not params.auto_qc:
                    break

                final_qc_fail, unchecked = _run_qc_checks_for_attempt(
                    item=item, char=char, actual_roster=actual_roster,
                    should_censor=should_censor, is_char_otokonoko=is_char_otokonoko,
                    attempt=attempt, params=params, validate_fn=validate_fn,
                    is_censor_req_fn=is_censor_req_fn, quiet=quiet,
                )
                if final_qc_fail is None and unchecked is None:
                    final_qc_fail = _content_mismatch_reason(item, attempt, max_attempts, quiet)
                if unchecked is not None or final_qc_fail is None:
                    break
                if max_attempts > 1:
                    best = remember_if_better(
                        best, out_path=item.out_path, attempt=attempt,
                        seed=item.target.seed, reason=final_qc_fail,
                    )
                if final_qc_fail.startswith(CONTENT_MISMATCH_PREFIX) and attempt >= MAX_CONTENT_RETRIES:
                    break
            final_qc_fail = _restore_best_attempt_if_needed(item, best, final_qc_fail, unchecked, quiet)
            if final_qc_fail and final_qc_fail.startswith(CONTENT_MISMATCH_PREFIX):
                final_qc_fail = None  # 내용 차이는 불량이 아니라 경고로 남긴다 (다음 배치마다 재생성되는 것 방지)
        finally:
            best_attempt_path(item.out_path).unlink(missing_ok=True)

        warnings = _collect_tag_warnings(item, quiet) if params.auto_qc else None
        apply_face_mole(item, char, quiet)
        duration = time.time() - item_start
        if not quiet:
            print(f" [완료: {duration:.1f}초]", end="")
        _apply_post_censor_if_needed(
            should_censor=should_censor, apply_censor_fn=apply_censor_fn,
            item=item, char=char, actual_roster=actual_roster,
            is_char_otokonoko=is_char_otokonoko, params=params, quiet=quiet,
        )
        if not quiet:
            print()

        return GenerationResult(
            target=item.target, success=True, image_path=item.out_path, duration_sec=duration,
            qc_passed=None if unchecked else (final_qc_fail is None),
            qc_reason=unchecked or final_qc_fail, retries=attempt, qc_warnings=warnings,
        )
    except ComfyClientError as ce:
        duration = time.time() - item_start
        if not quiet:
            print(f" [실패: {ce}]")
        return GenerationResult(target=item.target, success=False, duration_sec=duration, error_message=str(ce))
    except Exception as ge:
        duration = time.time() - item_start
        if not quiet:
            print(f" [예외 발생: {ge}]")
        return GenerationResult(target=item.target, success=False, duration_sec=duration, error_message=str(ge))


execute_comfy_with_qc = execute_comfy_with_qc_and_censor
