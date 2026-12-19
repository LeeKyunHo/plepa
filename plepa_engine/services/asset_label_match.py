"""
plepa_engine.services.asset_label_match
포즈 팩 작품의 에셋 파일명과 현재 팩 포즈 이름을 대조한다.

팩을 새로 짜면 같은 번호가 전혀 다른 포즈가 될 수 있어, 번호만으로 "이미 만든 이미지"로 보면 안 된다.
코어 포즈 DB 작품은 이름만 바뀐 같은 포즈가 많으므로 대조하지 않는다(`pack_label_map`이 None).
"""

from __future__ import annotations

import os
from pathlib import Path
import re
import shutil
from typing import Any, Dict, List, Mapping, Optional
import uuid

_UPSCALE_SUFFIX_RE = re.compile(r"_4k$", re.IGNORECASE)
_LABEL_NOISE_RE = re.compile(r'[\W_]+')


def normalize_label(label: Optional[str]) -> str:
    """파일명 라벨과 DB 라벨을 같은 형태로 맞춘다(공백·밑줄·문장부호·4K 접미사 제거)."""
    return _LABEL_NOISE_RE.sub("", _UPSCALE_SUFFIX_RE.sub("", (label or "").strip()))


def label_matches(file_label: Optional[str], pose_label: Optional[str]) -> bool:
    """파일명에 라벨이 없으면(번호만 있는 파일) 대조할 수 없으므로 일치로 본다."""
    got, want = normalize_label(file_label), normalize_label(pose_label)
    return not got or not want or got == want


def pack_label_map(roster: str) -> Optional[Dict[str, str]]:
    """팩 작품이면 {코드: 포즈 이름}, 아니면(또는 팩을 읽을 수 없으면) None."""
    from plepa_engine.services.pose_packs import roster_has_pack
    from plepa_engine.services.pose_service import default_pose_service

    if not roster_has_pack(roster):
        return None
    try:
        db = default_pose_service.load_pose_db(engine="sdxl", roster=roster)
    except Exception:  # noqa: BLE001 - 팩이 깨져 있어도 이미지 목록은 보여야 한다
        return None
    return {code: entry.label for code, entry in db.items()}


def is_stale(code: str, file_label: Optional[str], labels: Optional[Mapping[str, str]]) -> bool:
    """현재 팩에서 같은 번호가 다른 포즈를 가리키는 옛 이미지인지 판정한다."""
    return bool(labels) and code in labels and not label_matches(file_label, labels[code])


def current_codes(assets: List[Dict[str, Any]]) -> set:
    """옛 이미지를 뺀, 실제로 만들어진 포즈 코드 집합."""
    return {a["code"] for a in assets if not a.get("stale")}


def file_label(path: Path, prefix: str, code: str) -> str:
    """`{prefix}_{code}_{label}` 파일명에서 라벨만 꺼낸다."""
    stem = path.stem
    head = f"{prefix}_{code}"
    return stem[len(head):].lstrip("_") if stem.startswith(head) else ""


def pick_origin(candidates: List[Path], target: Path, prefix: str, code: str, strict: bool) -> Optional[Path]:
    """target과 짝이 맞는 `_origin` 원본을 고른다. 같은 이름 > (strict면) 같은 포즈 이름 > 첫 후보."""
    same_name = next((c for c in candidates if c.name == target.name), None)
    if same_name is not None:
        return same_name
    if strict:
        want = file_label(target, prefix, code)
        return next((c for c in candidates if label_matches(file_label(c, prefix, code), want)), None)
    return candidates[0] if candidates else None


def restore_file_from_origin(
    origin_dir: Path,
    asset_dir: Path,
    prefix: str,
    code_str: str,
    subfolder: str,
    file_name: Optional[str] = None,
    pose_label: Optional[str] = None,
) -> bool:
    """_origin 백업 원본을 임시파일 경유 os.replace로 원자적 복원합니다.
    file_name은 복원할 본체 파일명, pose_label은 팩 작품의 현재 포즈 이름(다른 포즈의 옛 원본이 덮는 것을 막음)입니다."""
    if not origin_dir.is_dir() or not asset_dir.is_dir():
        return False

    matches = list(origin_dir.rglob(f"{prefix}_{code_str}*"))
    if not matches:
        return False

    sub_asset_dir = asset_dir / subfolder
    existing_targets = list(asset_dir.rglob(f"{prefix}_{code_str}*"))
    if file_name:
        existing_targets = [t for t in existing_targets if t.name == file_name]
    elif pose_label is not None:
        existing_targets = [t for t in existing_targets if label_matches(file_label(t, prefix, code_str), pose_label)]
    if existing_targets:
        dst_file = existing_targets[0]
        src_file = pick_origin(matches, dst_file, prefix, code_str, strict=pose_label is not None)
    else:
        src_file = next(
            (m for m in matches if pose_label is None or label_matches(file_label(m, prefix, code_str), pose_label)), None
        )
    if src_file is None:
        return False
    if not existing_targets:
        sub_asset_dir.mkdir(parents=True, exist_ok=True)
        dst_file = sub_asset_dir / src_file.name

    dst_file.parent.mkdir(parents=True, exist_ok=True)
    temp_dst = dst_file.with_name(f".{dst_file.stem}_{uuid.uuid4().hex[:6]}.tmp{dst_file.suffix}")
    try:
        shutil.copyfile(src_file, temp_dst)
        os.replace(temp_dst, dst_file)
        os.utime(dst_file, None)
    finally:
        if temp_dst.exists():
            temp_dst.unlink(missing_ok=True)
    return True
