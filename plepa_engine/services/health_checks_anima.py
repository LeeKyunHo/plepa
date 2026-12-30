"""
plepa_engine.services.health_checks_anima
애니마 진단: 포즈 자료, 등급 기록, 문구 변환, ComfyUI 모델 파일.

포즈 수나 코드를 고정해 두지 않습니다. 포즈를 고치거나 더해도 이 파일은 바꾸지 않습니다.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Callable, Dict, List, Tuple

from plepa_engine import anima_pairs
from plepa_engine.anima import convert_prompts
from plepa_engine.anima_grades import load_grades, pose_stamps
from plepa_engine.anima_preview import current_checkpoint, preview
from plepa_engine.anima_profiles import matching_file
from plepa_engine.anima_prompt_rules import check_pose
from plepa_engine.config import ANIMA_CLIP, ANIMA_VAE
from plepa_engine.models import CharacterAppearance, CharacterConfig
from plepa_engine.services.health_checks_core import DiagnosticResult
from plepa_engine.services.pose_service import default_pose_service

Outcome = Tuple[str, str, List[str]]  # (상태, 한 줄 설명, 자세히)
CATEGORY = "애니마"


def _run(index: int, name: str, check: Callable[[], Outcome]) -> DiagnosticResult:
    start = time.perf_counter()
    try:
        status, message, details = check()
    except Exception as ex:
        status, message, details = "FAIL", f"점검하지 못했습니다: {ex}", []
    return DiagnosticResult(index, CATEGORY, name, status, message, (time.perf_counter() - start) * 1000.0, details)


def _anima_poses() -> Dict[str, Any]:
    db = default_pose_service.load_pose_db(engine="anima")
    return {code: db[code] for code in pose_stamps()}


def _missing_guides(poses: Dict[str, Any]) -> List[str]:
    missing = []
    for code, pose in poses.items():
        meta = anima_pairs.pair_meta(pose)
        if not meta:
            continue
        short = meta.get("short_bottom") or {}
        names = [meta["depth"], *(slot["mask"] for slot in meta["slots"]), short.get("depth"), short.get("mask")]
        missing += [f"{code}: {name}" for name in names if name and not (Path(meta["dir"]) / name).is_file()]
    return missing


def _check_poses() -> Outcome:
    poses = _anima_poses()
    if not poses:
        return "FAIL", "애니마 포즈를 읽지 못했습니다 (data/anima_poses)", []
    missing = _missing_guides(poses)
    if missing:
        return "FAIL", f"가이드 그림이 {len(missing)}개 없습니다", missing
    notes = [f"{code} {note}" for code, pose in poses.items() for note in check_pose(pose)]
    if notes:
        return "WARN", f"포즈 {len(poses)}개 가운데 문구를 확인할 곳이 {len(notes)}곳 있습니다", notes
    return "PASS", f"포즈 {len(poses)}개의 문구와 가이드 그림 정상", []


def _check_grades() -> Outcome:
    codes, grades = set(pose_stamps()), load_grades()
    stale = sorted(code for code, item in grades.items() if item["stale"])
    untested, orphan = sorted(codes - set(grades)), sorted(set(grades) - codes)
    details = []
    if stale:
        details.append(f"시험한 뒤 포즈가 바뀜: {', '.join(stale)}")
    if untested:
        details.append(f"시험 기록이 없음: {', '.join(untested)}")
    if stale or untested:
        details.append("다시 뽑아 본 뒤 scripts/build_pose_grades.py --add 코드 성공/장수로 적습니다")
    if orphan:
        details.append(f"포즈는 없고 기록만 남음: {', '.join(orphan)} (grades.json에서 지움)")
    if details:
        return "WARN", f"등급을 다시 확인할 포즈가 {len(stale) + len(untested) + len(orphan)}개 있습니다", details
    return "PASS", f"포즈 {len(codes)}개의 등급이 지금 내용과 맞음", []


def _sample(gender: str, prefix: str = "health") -> CharacterConfig:
    count = "1girl" if gender == "female" else "1boy"
    return CharacterConfig(
        prefix=prefix, name="진단용", gender=gender, appearance=CharacterAppearance(face_and_hair="", physique="", outfit=""),
        sdxl_positive=f"masterpiece, best quality BREAK {count}, solo, adult, long brown hair, brown eyes, white shirt, long grey skirt",
    )


def _check_prompts() -> Outcome:
    ckpt = current_checkpoint()
    poses = _anima_poses()
    cast = [_sample("female"), _sample("female", "health2"), _sample("otokonoko", "health3")]
    problems = []
    for code, pose in poses.items():
        shown = preview(cast[0], pose, ckpt, cast[1 : len((anima_pairs.pair_meta(pose) or {}).get("slots", [])) or 1])
        text = " ".join([shown.positive, *(region for _, region in shown.regions)])
        problems += [f"{code}: '{word}'이(가) 남음" for word in ("BREAK", "artist:", "clean pale skin") if word in text]
        if "masterpiece" not in shown.positive:
            problems.append(f"{code}: 품질 문구가 없음")
    if not convert_prompts("1girl", None, "female", False, ckpt)[1]:
        problems.append("부정 문구가 비어 있음")
    if problems:
        return "FAIL", f"애니마에 맞지 않는 문구가 {len(problems)}곳 있습니다", problems
    return "PASS", f"포즈 {len(poses)}개의 최종 문구 변환 정상", [f"모델: {ckpt}"]


def _check_models(client: Any, node_options: Callable[[str, str, str], List[str]]) -> Outcome:
    if not client.check_connection():
        return "WARN", "ComfyUI가 꺼져 있어 모델 파일을 확인하지 못했습니다", []
    ckpt = current_checkpoint()
    wanted = (
        ("모델", ckpt, "CheckpointLoaderSimple", "ckpt_name"),
        ("텍스트 인코더", ANIMA_CLIP, "CLIPLoader", "clip_name"),
        ("VAE", ANIMA_VAE, "VAELoader", "vae_name"),
        ("2~3인 깊이 가이드", matching_file(ckpt, anima_pairs.DEPTH_MODEL), "ModelPatchLoader", "name"),
    )
    missing, found = [], []
    for title, name, node, field in wanted:
        (found if name in node_options(client.base_url, node, field) else missing).append(f"{title}: {name}")
    if missing:
        return "FAIL", f"ComfyUI에 없는 파일이 {len(missing)}개 있습니다", missing + ["1인만 뽑을 때는 깊이 가이드가 없어도 됩니다"]
    return "PASS", "생성에 필요한 파일 4개가 모두 있음", found


def run_anima_checks(client: Any = None, node_options: Any = None) -> List[DiagnosticResult]:
    """애니마 진단 전체. client가 없으면 모델 파일은 보지 않습니다."""
    results = [
        _run(1, "포즈 문구와 가이드 그림", _check_poses),
        _run(2, "포즈 등급 기록", _check_grades),
        _run(3, "최종 문구 변환", _check_prompts),
    ]
    if client is not None:
        results.append(_run(4, "ComfyUI 모델 파일", lambda: _check_models(client, node_options)))
    return results
