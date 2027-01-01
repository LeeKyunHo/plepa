"""
plepa_engine.services.asset_helpers
캐릭터 에셋 스캔, 휴지통 번들 이동/복원, _origin 복원, 비규격 에셋 탐색 및 완비율 감사 헬퍼.
"""

from __future__ import annotations

import logging
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from plepa_engine.services.asset_label_match import (  # noqa: F401 - restore_file_from_origin은 기존 import 경로 유지용
    current_codes,
    is_stale,
    pick_origin,
    restore_file_from_origin,
)
from plepa_engine.services.asset_scope import is_archived, list_live_files
from plepa_engine.services.repository import Repository

logger = logging.getLogger(__name__)


def _code_sort_key(k: str) -> Tuple[int, Any, Any]:
    """숫자 단독(000) -> 영문+숫자(A00, C01, N01) -> 일반 문자열 정렬 키."""
    if k.isdigit():
        return (0, "", int(k))
    if len(k) >= 2 and k[0].isalpha() and k[1:].isdigit():
        return (1, k[0].upper(), int(k[1:]))
    return (2, k, 0)


def _collect_code_items(
    files: Sequence[Path],
    origin_dir: Path,
    prefix: str,
    *,
    variant_key: str = "",
    labels: Optional[Mapping[str, str]] = None,
) -> List[Dict[str, Any]]:
    """파일 목록에서 코드별 최신 에셋 메타데이터 리스트를 구성합니다.
    labels(팩 포즈 이름)가 있으면 이름이 맞는 파일을 우선하고, 옛 이미지뿐인 코드는 stale=True로 표시합니다."""
    items_by_code: Dict[str, Dict[str, Any]] = {}
    pattern = re.compile(rf"^{re.escape(prefix)}_([A-Za-z0-9]+)(?:_(.*?))?(?:_censored)?\.(webp|png)$")

    for f in files:
        if not f.is_file():
            continue
        m = pattern.match(f.name)
        if not m:
            continue

        code = m.group(1)
        raw_label = m.group(2) or ""
        is_censored = "_censored" in f.name
        stale = is_stale(code, raw_label, labels)
        known = items_by_code.get(code)
        if known is not None and known["stale"] != stale:
            if stale:
                continue  # 현재 포즈 이미지가 이미 있으면 옛 이미지는 무시
            del items_by_code[code]
        if code not in items_by_code:
            items_by_code[code] = {
                "code": code,
                "label": raw_label,
                "variant": variant_key,
                "path": None,
                "censored_path": None,
                "origin_path": None,
                "size_bytes": 0,
                "mtime": 0.0,
                "stale": stale,
            }

        if is_censored:
            items_by_code[code]["censored_path"] = f
        else:
            items_by_code[code]["path"] = f
            items_by_code[code]["label"] = raw_label or items_by_code[code]["label"]
            items_by_code[code]["size_bytes"] = f.stat().st_size
            items_by_code[code]["mtime"] = f.stat().st_mtime

            if origin_dir.is_dir():
                origin_cand = origin_dir / f.name
                if not origin_cand.is_file():
                    code_matches = list(origin_dir.rglob(f"{prefix}_{code}*"))
                    origin_cand = pick_origin(code_matches, f, prefix, code, strict=labels is not None) or origin_cand
                if origin_cand.is_file():
                    items_by_code[code]["origin_path"] = origin_cand
                    if not items_by_code[code]["censored_path"]:
                        items_by_code[code]["censored_path"] = f

    return [v for _, v in sorted(items_by_code.items(), key=lambda x: _code_sort_key(x[0])) if v["path"] is not None]


def scan_character_assets(
    asset_dir: Path, origin_dir: Path, prefix: str, labels: Optional[Mapping[str, str]] = None,
) -> List[Dict[str, Any]]:
    """캐릭터 에셋 디렉터리를 스캔해 코드별 정렬된 메타데이터 목록을 반환합니다."""
    if not asset_dir.is_dir():
        return []
    return _collect_code_items(list_live_files(asset_dir, f"{prefix}_*"), origin_dir, prefix, labels=labels)


def scan_character_variant_groups(
    asset_dir: Path,
    origin_dir: Path,
    prefix: str,
    profile_order: Optional[Sequence[str]] = None,
    labels: Optional[Mapping[str, str]] = None,
) -> List[Tuple[str, List[Dict[str, Any]]]]:
    """`ckpt_*` 변형(멀티 의상·체크포인트)별로 에셋을 분리 스캔해 정렬된 `(variant_key, items)` 목록을 반환합니다."""
    if not asset_dir.is_dir():
        return []
    buckets: Dict[str, List[Path]] = {}
    for f in list_live_files(asset_dir, f"{prefix}_*"):
        rel_parts = f.relative_to(asset_dir).parts
        v_key = rel_parts[0][5:] if (len(rel_parts) > 1 and rel_parts[0].startswith("ckpt_")) else ""
        buckets.setdefault(v_key, []).append(f)

    ordered_keys: List[str] = []
    if "" in buckets:
        ordered_keys.append("")
    for pk in (profile_order or ()):
        if pk in buckets and pk not in ordered_keys:
            ordered_keys.append(pk)
    for k in sorted(buckets):
        if k not in ordered_keys:
            ordered_keys.append(k)

    out: List[Tuple[str, List[Dict[str, Any]]]] = []
    for k in ordered_keys:
        items = _collect_code_items(buckets[k], origin_dir, prefix, variant_key=k, labels=labels)
        if items:
            out.append((k, items))
    return out


def move_asset_bundle_to_trash(repo: Repository, file_path: Path) -> Dict[str, Any]:
    """에셋 및 쌍둥이 원본(_origin)을 휴지통으로 안전 이동하고 복원용 이력을 반환합니다."""
    p = Path(file_path).resolve()
    if not p.is_file():
        return {"success": False, "filename": p.name, "moved": [], "code": None, "prefix": None}

    moved: List[Dict[str, str]] = []
    main_trash = repo.move_to_trash(p)
    if main_trash:
        moved.append({"original": str(p), "trash": str(main_trash)})

    m = re.match(r"^([a-zA-Z0-9]+)_([a-zA-Z0-9]+)", p.name)
    prefix = m.group(1) if m else None
    code = m.group(2) if m else None

    if prefix:
        for parent in p.parents:
            if parent.name == prefix and parent.parent.name == "assets":
                origin_root = parent.parent / f"{prefix}_origin"
                if origin_root.is_dir():
                    sub_rel = p.parent.relative_to(parent)
                    for cand in (origin_root / sub_rel / p.name, origin_root / p.name):
                        if cand.is_file():
                            o_trash = repo.move_to_trash(cand)
                            if o_trash:
                                moved.append({"original": str(cand), "trash": str(o_trash)})
                break

    return {
        "success": len(moved) > 0,
        "filename": p.name,
        "moved": moved,
        "code": code,
        "prefix": prefix,
    }


def restore_trash_bundle(moved_list: List[Dict[str, str]], projects_dir: Path) -> bool:
    """휴지통으로 이동되었던 에셋 번들을 원래 위치로 원자적으로 복원(Undo)합니다."""
    projects_root = projects_dir.resolve()
    success = True
    for item in moved_list:
        tmp_restore: Optional[Path] = None
        try:
            trash_p = Path(item["trash"]).resolve()
            orig_p = Path(item["original"]).resolve()
            if not trash_p.is_relative_to(projects_root) or not orig_p.is_relative_to(projects_root):
                success = False
                continue
            if trash_p.is_file():
                orig_p.parent.mkdir(parents=True, exist_ok=True)
                try:
                    os.replace(trash_p, orig_p)
                except OSError:
                    tmp_restore = orig_p.parent / f".tmp_{uuid.uuid4().hex[:6]}_{orig_p.name}"
                    shutil.copy2(trash_p, tmp_restore)
                    os.replace(tmp_restore, orig_p)
                    trash_p.unlink(missing_ok=True)
        except Exception as exc:
            logger.warning("에셋 복원 실패 (%s): %s", item.get("original"), exc)
            if tmp_restore and tmp_restore.exists():
                tmp_restore.unlink(missing_ok=True)
            success = False
    return success


# 로스터 공용 에셋 폴더명 -> (필터 키, 표시 라벨). 목록에 없는 폴더는 폴더명을 그대로 씁니다.
_SHARED_FOLDER_TYPES: Dict[str, Tuple[str, str]] = {
    "npc": ("npc", "NPC"),
    "mon": ("monster", "몬스터"),
    "monster": ("monster", "몬스터"),
    "bg": ("background", "배경 (BG)"),
    "food": ("food", "음식"),
    "sample": ("sample", "비규격/샘플"),
}
_MISC_EXTS = {".webp", ".png", ".jpg", ".jpeg"}
_POSE_FILE_PATTERN = re.compile(r"^.+_[A-Za-z0-9]+(?:_.*)?\.(webp|png)$")


def _classify_shared_asset(rel_parts: Sequence[str], char_prefixes: set[str]) -> Optional[Tuple[str, str]]:
    """assets/ 하위 파일의 (type, 라벨)을 판정합니다. 캐릭터 포즈 에셋이면 None을 반환합니다."""
    folders = rel_parts[:-1]
    is_shared = (
        bool(folders)
        and folders[0] not in char_prefixes
        and not any(d.startswith("_") or d.endswith("_origin") for d in folders)
    )
    if is_shared:
        return _SHARED_FOLDER_TYPES.get(folders[-1].lower(), (folders[-1], folders[-1]))
    return None if _POSE_FILE_PATTERN.match(rel_parts[-1]) else ("sample", "비규격/샘플")


def scan_misc_assets_in_roster(roster_dir: Path) -> List[Dict[str, Any]]:
    """레퍼런스, 배경, NPC·몬스터 등 공용 에셋, 비정규 샘플을 수집하여 최신 수정 순으로 반환합니다."""
    if not roster_dir.is_dir():
        return []

    results: List[Dict[str, Any]] = []

    def _add(f: Path, type_key: str, label: str) -> None:
        st = f.stat()
        results.append({
            "name": f.name,
            "category": label,
            "type": type_key,
            "path": f,
            "size_bytes": st.st_size,
            "mtime": st.st_mtime,
            "folder": f.parent.relative_to(roster_dir).as_posix(),
        })

    def _images(folder: Path) -> List[Path]:
        if not folder.is_dir():
            return []
        return [f for f in sorted(folder.rglob("*")) if f.is_file() and f.suffix.lower() in _MISC_EXTS]

    for f in _images(roster_dir / "references"):
        _add(f, "reference", "레퍼런스 (창고)" if f.parent.name != "references" else "레퍼런스")
    for f in _images(roster_dir / "backgrounds"):
        _add(f, "background", "배경 (BG)")

    assets_dir = roster_dir / "assets"
    char_prefixes = {f.stem for f in (roster_dir / "characters").glob("*.json")}
    for f in _images(assets_dir):
        rel_parts = f.relative_to(assets_dir).parts
        if is_archived(rel_parts):
            continue
        kind = _classify_shared_asset(rel_parts, char_prefixes)
        if kind is not None:
            _add(f, *kind)

    results.sort(key=lambda x: x["mtime"], reverse=True)
    return results


def build_character_audit_summary(
    char_obj: Any,
    char_expected_codes: List[str],
    assets: List[Dict[str, Any]],
    pose_db: Dict[str, Any],
) -> Dict[str, Any]:
    """단일 캐릭터 에셋 완비율 및 라벨 불일치·원본 백업 감사 요약을 산출합니다."""
    assets_by_code = {a["code"]: a for a in assets}
    present_codes = current_codes(assets) & set(char_expected_codes)
    missing_codes = [c for c in char_expected_codes if c not in present_codes]

    outdated_labels = 0
    for code, a in assets_by_code.items():
        if code in pose_db:
            clean_file_label = (a["label"] or "").replace("_", "").replace(" ", "")
            clean_canon_label = (pose_db[code].label or "").replace("_", "").replace(" ", "")
            if clean_file_label and clean_canon_label and clean_file_label != clean_canon_label:
                outdated_labels += 1

    origin_count = sum(1 for a in assets if a.get("origin_path") is not None)
    expected_count = len(char_expected_codes)
    present_count = len(present_codes)
    rate = round((present_count / expected_count * 100), 1) if expected_count > 0 else 0.0

    return {
        "prefix": char_obj.prefix,
        "name": char_obj.name,
        "gender": char_obj.gender,
        "expected_count": expected_count,
        "present_count": present_count,
        "missing_codes": missing_codes,
        "missing_count": len(missing_codes),
        "completion_rate": rate,
        "outdated_labels": outdated_labels,
        "origin_count": origin_count,
    }
