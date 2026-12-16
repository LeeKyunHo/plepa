"""
plepa_engine.precheck_pack
작품별 포즈 팩 작품의 이미지 생산 사전 점검.

팩 작품은 코어 포즈 규칙(번호 대역·섹션)·배경 매핑·POSE_MAPPING.md 동기화 대신 아래를 본다.
1. 팩 파일: 지정 파일 존재, 발행 잠금, 스키마 검증(오류·경고)
2. background_overrides: 팩 배경에 없는 키
3. 캐릭터 JSON 규칙(코어와 같음)
4. 전 캐릭터·프로필 × 팩 포즈 조립: 커스텀 의상 칸 누락, 누드 판정 일치, 조립 예외
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from plepa_engine.config import PROJECTS_DIR, SDXL_POSE_DB_PATH
from plepa_engine.models import CharacterConfig, PoseEntry
from plepa_engine.pipeline.pack_rules import PackOutfitError, is_custom_outfit_slot, pack_allows_character, pack_characters
from plepa_engine.precheck_rules import check_character_json_rules
from plepa_engine.prompt_builder import assemble_sdxl_prompt, resolve_pose_outfit_slot
from plepa_engine.services.pose_packs import (
    PACKS_DIR_NAME,
    PosePackError,
    _read_json,
    build_pack_entries,
    pack_version_path,
    read_pack_pin,
    validate_pack,
    verify_pack_lock,
)


def load_pack_for_precheck(
    roster: str, report: Any, projects_dir: Optional[Path] = None, packs_dir: Optional[Path] = None
) -> Optional[Dict[str, PoseEntry]]:
    """팩을 검증하며 읽어 포즈 목록을 돌려준다. 오류가 있으면 report에 적고 None."""
    projects_dir = Path(projects_dir or PROJECTS_DIR)
    packs_dir = Path(packs_dir or SDXL_POSE_DB_PATH.parent / PACKS_DIR_NAME)
    try:
        pin = read_pack_pin(projects_dir, roster)
        if pin is None:
            return None
        pack_id, version = pin["pack"], pin["version"]
        path = pack_version_path(packs_dir, pack_id, version)
        if not path.is_file():
            raise PosePackError(f"지정한 팩 파일이 없습니다: {path}")
        if not verify_pack_lock(packs_dir, pack_id, version):
            report.warnings.append(f"[포즈팩] {pack_id} v{version}는 발행 잠금에 없는 초안입니다")
        data = _read_json(path)
        report.warnings.extend(f"[포즈팩] {msg}" for msg in validate_pack(data, pack_id, version))
    except PosePackError as exc:
        report.errors.append(f"[포즈팩] {roster}: {exc}")
        return None
    known = set(data.get("backgrounds") or {})
    for key in pin["background_overrides"]:
        if key not in known:
            report.errors.append(f"[포즈팩배경] {roster}/pose_pack.json background_overrides의 {key!r}가 팩 배경에 없습니다")
    try:
        return build_pack_entries(data, pack_id, version, background_overrides=pin["background_overrides"])
    except PosePackError as exc:
        report.errors.append(f"[포즈팩] {roster}: {exc}")
        return None


def simulate_pack_combinations(char: Any, tag: str, db: Dict[str, PoseEntry], report: Any) -> None:
    """한 캐릭터(또는 프로필)로 팩 포즈 전부를 조립해 의상 칸·누드 판정·예외를 확인한다."""
    for code, pose in db.items():
        if not pack_allows_character(pose, getattr(char, "prefix", None)):
            continue  # characters로 다른 캐릭터 전용인 포즈는 조립하지 않는다
        report.total_combinations_checked += 1
        slot = resolve_pose_outfit_slot(pose)
        try:
            _pos, _neg, is_nude = assemble_sdxl_prompt(char, pose)
        except PackOutfitError:
            report.errors.append(f"[팩의상] {tag}:{code} 의상 칸 {slot!r}가 캐릭터에 없습니다")
            continue
        except Exception as exc:  # noqa: BLE001 - 조립 실패는 모두 점검 오류로 보고
            report.errors.append(f"[팩조립] {tag}:{code} 프롬프트 조립 실패: {type(exc).__name__}: {exc}")
            continue
        if slot == "nude" and not is_nude:
            report.errors.append(f"[팩의상] {tag}:{code} nude 칸인데 누드로 판정되지 않음")
        elif is_custom_outfit_slot(slot) and is_nude:
            report.errors.append(f"[팩의상] {tag}:{code} 의상 칸({slot})인데 누드로 판정됨")


def run_pack_precheck(
    roster: str, report: Any, chars: List[Tuple[str, Any, Path]], db: Optional[Dict[str, PoseEntry]] = None
) -> Any:
    """팩 작품 사전 점검 본체. chars는 list_characters 결과."""
    db = db if db is not None else load_pack_for_precheck(roster, report)
    if db is None:
        return report
    report.total_poses = len(db)
    report.total_characters = len(chars)
    if not chars:
        report.errors.append(f"[캐릭터규칙] 로스터 '{roster}'에 등록된 캐릭터가 없습니다.")
        return report
    known = {str(c.prefix).lower() for _, c, _ in chars}
    for code, pose in db.items():
        for pfx in pack_characters(pose) or ():
            if pfx not in known:
                report.warnings.append(f"[포즈팩] {code}: characters의 {pfx!r}에 해당하는 캐릭터가 작품에 없습니다")
    for _, char, char_path in chars:
        pfx = char.prefix
        check_character_json_rules(char, pfx, report)
        base_cfg = CharacterConfig.from_dict(char.model_dump(), file_path=char_path)
        simulate_pack_combinations(base_cfg, pfx, db, report)
        for prof_key in getattr(char, "profiles", {}) or {}:
            prof_char = base_cfg.with_profile(prof_key)
            tag = f"{pfx}[{prof_key}]"
            check_character_json_rules(prof_char, tag, report)
            simulate_pack_combinations(prof_char, tag, db, report)
    return report
