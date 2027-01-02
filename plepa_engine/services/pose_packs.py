"""
plepa_engine.services.pose_packs
작품별 포즈 팩(data/pose_packs/<팩>/v<버전>.json) 읽기·검증·버전 고정 확인.

작품 폴더에 pose_pack.json이 있으면 그 팩만 불러오고, 코어 DB·전역 테마·작품 이벤트는 합치지 않는다.
팩 포즈의 명시 필드는 PoseEntry.flags["pack"]에 담는다(기존 flags 키와 이름 공간 분리).
쓰는 법: docs/운영/포즈_팩_안내.md
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from plepa_engine.models import PoseEntry
from plepa_engine.pipeline.pack_rules import PACK_FLAG_KEY
from plepa_engine.prompt_builder import DEFAULT_THEME_OUTFITS

logger = logging.getLogger(__name__)
_LOGGED_PACK_KEYS: set = set()

PIN_FILE_NAME = "pose_pack.json"
LOCK_FILE_NAME = "versions.lock.json"
PACKS_DIR_NAME = "pose_packs"
PACK_SECTION = "pack"

FIELD_CHOICES: Dict[str, Tuple[str, ...]] = {
    "scene": ("daily", "romance", "adult"),
    "people": ("solo", "pair", "pov"),
    "background": ("always", "auto", "none"),
    "orientation": ("portrait", "landscape"),
    "censor": ("none", "auto", "required"),
    "stability": ("stable", "unstable"),
}
REQUIRED_POSE_FIELDS: Tuple[str, ...] = ("label", "prompt", "outfit") + tuple(FIELD_CHOICES)
BUILTIN_OUTFIT_SLOTS = frozenset({"default", "nude", *DEFAULT_THEME_OUTFITS})
_OPTIONAL_FIELD_TYPES: Dict[str, Tuple[type, ...]] = {
    "mob_shadow": (bool,), "sort_order": (int,), "mob_tier": (int,), "target_gender": (str,),
    "prompt_female": (str,), "prompt_otokonoko": (str,), "partner_pos": (str,), "negative_add": (str,),
    "description": (str,), "group": (str,), "controlnets": (list, dict), "characters": (list,),
}
_PACK_ID_RE = re.compile(r"^[a-z0-9_]+$")
_CODE_RE = re.compile(r"^\d{3}$")
_PREFIX_RE = re.compile(r"^[a-z0-9_]+$")


class PosePackError(ValueError):
    """팩 지정·파일·스키마·버전 고정 오류."""


def read_pack_pin(projects_dir: Path, roster: Optional[str]) -> Optional[Dict[str, Any]]:
    """작품 폴더의 pose_pack.json을 읽는다. 파일이 없으면 None(기존 방식 유지)."""
    if not roster:
        return None
    pin_path = Path(projects_dir) / roster / PIN_FILE_NAME
    if not pin_path.is_file():
        return None
    pin = _read_json(pin_path)
    pack_id = pin.get("pack")
    version = pin.get("version")
    if not isinstance(pack_id, str) or not _PACK_ID_RE.match(pack_id):
        raise PosePackError(f"{pin_path}: 'pack'은 영문 소문자·숫자·밑줄 이름이어야 합니다: {pack_id!r}")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise PosePackError(f"{pin_path}: 'version'은 1 이상의 정수여야 합니다: {version!r}")
    overrides = pin.get("background_overrides", {})
    if not isinstance(overrides, dict):
        raise PosePackError(f"{pin_path}: 'background_overrides'는 객체여야 합니다")
    return {"pack": pack_id, "version": version, "background_overrides": dict(overrides)}


def pack_version_path(packs_dir: Path, pack_id: str, version: int) -> Path:
    return Path(packs_dir) / pack_id / f"v{version}.json"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def verify_pack_lock(packs_dir: Path, pack_id: str, version: int) -> bool:
    """발행 잠금 파일과 해시를 대조한다. 잠금에 있으면 True, 없으면(미발행 초안) False. 불일치는 오류."""
    lock_path = Path(packs_dir) / LOCK_FILE_NAME
    if not lock_path.is_file():
        return False
    lock = _read_json(lock_path)
    key = f"{pack_id}/v{version}.json"
    expected = lock.get(key)
    if expected is None:
        return False
    actual = file_sha256(pack_version_path(packs_dir, pack_id, version))
    if actual != expected:
        raise PosePackError(f"발행된 팩 파일이 수정되었습니다({key}). 고친 내용은 새 버전으로 내야 합니다.")
    return True


def validate_pack(data: Dict[str, Any], pack_id: str, version: int) -> List[str]:
    """팩 전체를 검증한다. 오류는 PosePackError로 한꺼번에 보고하고, 경고 목록을 반환한다."""
    errors: List[str] = []
    warnings: List[str] = []
    if data.get("pack") != pack_id:
        errors.append(f"파일의 'pack'({data.get('pack')!r})이 지정한 팩({pack_id!r})과 다릅니다")
    if data.get("version") != version:
        errors.append(f"파일의 'version'({data.get('version')!r})이 지정한 버전({version})과 다릅니다")
    slots = data.get("outfit_slots", [])
    backgrounds = data.get("backgrounds", {})
    poses = data.get("poses")
    if not isinstance(slots, list) or not all(isinstance(s, str) and s for s in slots):
        errors.append("'outfit_slots'는 문자열 목록이어야 합니다")
        slots = []
    if not isinstance(backgrounds, dict) or not all(isinstance(v, str) for v in backgrounds.values()):
        errors.append("'backgrounds'는 {이름: 배경 문구} 객체여야 합니다")
        backgrounds = {}
    errors.extend(_validate_generation(data.get("generation")))
    if not isinstance(poses, dict) or not poses:
        errors.append("'poses'는 비어 있지 않은 객체여야 합니다")
        poses = {}
    allowed_outfits = BUILTIN_OUTFIT_SLOTS | {s.lower() for s in slots}
    for code, item in poses.items():
        errors.extend(_validate_pose(code, item, allowed_outfits, backgrounds, warnings))
    if errors:
        raise PosePackError(f"팩 {pack_id} v{version} 검증 실패 {len(errors)}건:\n- " + "\n- ".join(errors))
    return warnings


def _validate_generation(gen: Any) -> List[str]:
    if gen is None:
        return []
    if not isinstance(gen, dict):
        return ["'generation'은 객체여야 합니다"]
    errs = []
    for orient in ("portrait", "landscape"):
        size = gen.get(orient)
        if size is None:
            continue
        ok = isinstance(size, list) and len(size) == 2 and all(isinstance(v, int) and not isinstance(v, bool) and v > 0 for v in size)
        if not ok:
            errs.append(f"'generation.{orient}'는 [가로, 세로] 양의 정수 2개여야 합니다")
        elif (orient == "portrait") != (size[0] < size[1]):
            errs.append(f"'generation.{orient}' 크기 방향이 이름과 맞지 않습니다: {size}")
    return errs


def _resolve_backgrounds(data: Dict[str, Any], overrides: Optional[Dict[str, Any]], label: str) -> Dict[str, str]:
    """팩 배경에 작품의 background_overrides를 덮어쓴다. 팩에 없는 키는 경고 후 무시한다."""
    merged = dict(data.get("backgrounds") or {})
    for key, text in (overrides or {}).items():
        if key not in merged:
            logger.warning("[PosePack] %s background_overrides의 %r은 팩 배경에 없어 무시합니다.", label, key)
        elif not isinstance(text, str):
            raise PosePackError(f"{label} background_overrides[{key!r}]는 문자열이어야 합니다")
        else:
            merged[key] = text
    return merged


def _validate_pose(
    code: str, item: Any, allowed_outfits: frozenset, backgrounds: Dict[str, Any], warnings: List[str]
) -> List[str]:
    errs: List[str] = []
    if not _CODE_RE.match(str(code)):
        errs.append(f"{code}: 코드는 3자리 숫자여야 합니다")
    if not isinstance(item, dict):
        return errs + [f"{code}: 포즈 항목은 객체여야 합니다"]
    for field in REQUIRED_POSE_FIELDS:
        val = item.get(field)
        if not isinstance(val, str) or not val.strip():
            errs.append(f"{code}: 필수 필드 '{field}' 누락")
    for field, choices in FIELD_CHOICES.items():
        val = item.get(field)
        if isinstance(val, str) and val and val not in choices:
            errs.append(f"{code}: '{field}' 값 {val!r}은 {choices} 중 하나여야 합니다")
    outfit = str(item.get("outfit") or "").lower()
    if outfit and outfit not in allowed_outfits:
        errs.append(f"{code}: 의상 칸 {outfit!r}이 outfit_slots나 기존 칸에 없습니다")
    bg_mode, bg_id = item.get("background"), item.get("background_id")
    if bg_mode in ("always", "auto") and not bg_id:
        errs.append(f"{code}: background가 {bg_mode!r}이면 'background_id'가 필요합니다")
    if bg_id and bg_id not in backgrounds:
        errs.append(f"{code}: background_id {bg_id!r}이 backgrounds에 없습니다")
    for field, types in _OPTIONAL_FIELD_TYPES.items():
        if item.get(field) is not None and (not isinstance(item[field], types) or isinstance(item[field], bool) is not (bool in types)):
            errs.append(f"{code}: 선택 필드 '{field}' 형식이 잘못되었습니다")
    chars = item.get("characters")
    if isinstance(chars, list) and (not chars or any(not isinstance(c, str) or not _PREFIX_RE.match(c) for c in chars)):
        errs.append(f"{code}: 'characters'는 캐릭터 prefix(소문자·숫자·밑줄) 문자열의 비어 있지 않은 배열이어야 합니다")
    if item.get("mob_tier") is not None and item.get("mob_tier") not in (0, 1, 2, 3):
        errs.append(f"{code}: 'mob_tier'는 0~3이어야 합니다")
    if item.get("scene") == "adult" and item.get("censor") == "none":
        warnings.append(f"{code}: scene=adult인데 censor=none입니다(의도인지 확인)")
    if item.get("scene") == "daily" and item.get("censor") == "required":
        warnings.append(f"{code}: scene=daily인데 censor=required입니다(의도인지 확인)")
    return errs


def build_pack_entries(
    data: Dict[str, Any],
    pack_id: str,
    version: int,
    engine: str = "sdxl",
    background_overrides: Optional[Dict[str, Any]] = None,
) -> Dict[str, PoseEntry]:
    """검증된 팩 데이터를 {코드: PoseEntry}로 변환한다. 명시 필드는 flags["pack"]에 담는다."""
    entries: Dict[str, PoseEntry] = {}
    backgrounds = _resolve_backgrounds(data, background_overrides, f"{pack_id} v{version}")
    overridden = set(background_overrides or {}) & set(data.get("backgrounds") or {})
    sizes = {k: list(v) for k, v in (data.get("generation") or {}).items() if k in ("portrait", "landscape")}
    for code, item in data["poses"].items():
        bg_id = item.get("background_id")
        meta = {k: item[k] for k in FIELD_CHOICES}
        meta.update(
            id=pack_id,
            version=version,
            outfit=str(item["outfit"]).lower(),
            background_id=bg_id,
            background_text=backgrounds.get(bg_id, "") if bg_id else "",
            background_overridden=bool(bg_id and bg_id in overridden),
            sizes=sizes,
            group=item.get("group", ""),
        )
        if item.get("characters"):
            meta["characters"] = [str(c) for c in item["characters"]]
        raw = {
            "label": item["label"],
            "prompt": item["prompt"],
            "description": item.get("description", ""),
            "required_outfit": meta["outfit"],
            "negative_add": item.get("negative_add", ""),
            "mob_tier": item.get("mob_tier"),
            "partner_pos": item.get("partner_pos"),
            "controlnets": item.get("controlnets"),
            "mob_shadow": item.get("mob_shadow", False),
            "sort_order": item.get("sort_order"),
            "target_gender": item.get("target_gender"),
            "prompt_female": item.get("prompt_female", ""),
            "prompt_otokonoko": item.get("prompt_otokonoko", ""),
            "flags": {PACK_FLAG_KEY: meta},
        }
        entries[str(code)] = PoseEntry.from_dict(str(code), PACK_SECTION, raw, engine=engine)
    return entries


def load_pinned_pack_entries(
    projects_dir: Path, packs_dir: Path, roster: Optional[str], engine: str = "sdxl"
) -> Optional[Dict[str, PoseEntry]]:
    """작품에 팩이 지정되어 있으면 그 팩의 포즈만 반환한다. 지정이 없으면 None."""
    pin = read_pack_pin(projects_dir, roster)
    if pin is None:
        return None
    pack_id, version = pin["pack"], pin["version"]
    path = pack_version_path(packs_dir, pack_id, version)
    if not path.is_file():
        raise PosePackError(f"작품 {roster}가 지정한 팩 파일이 없습니다: {path}")
    published = verify_pack_lock(packs_dir, pack_id, version)
    data = _read_json(path)
    st = path.stat()
    log_key = (pack_id, version, st.st_mtime_ns, st.st_size, published)
    if log_key not in _LOGGED_PACK_KEYS:
        _LOGGED_PACK_KEYS.add(log_key)
        pack_warns = validate_pack(data, pack_id, version)
        if pack_warns:
            sample = ", ".join(w.split(":", 1)[0] for w in pack_warns[:6])
            more = f" 외 {len(pack_warns) - 6}건" if len(pack_warns) > 6 else ""
            logger.warning("[PosePack] %s v%s 검증 주의 %d건 (%s%s)", pack_id, version, len(pack_warns), sample, more)
        if not published:
            logger.warning("[PosePack] %s v%s는 발행 잠금에 없는 초안입니다(수정 감지 안 됨).", pack_id, version)
    else:
        validate_pack(data, pack_id, version)
    return build_pack_entries(data, pack_id, version, engine=engine, background_overrides=pin["background_overrides"])


class PackReadOnlyError(PosePackError):
    """팩 작품의 포즈를 편집하려 할 때. 팩은 새 버전으로만 고친다."""


def ensure_pose_editable(roster: Optional[str]) -> None:
    """팩 작품이면 포즈 편집을 거부한다. 포즈 편집 서비스가 저장 전에 부른다."""
    if roster_has_pack(roster):
        raise PackReadOnlyError(
            f"작품 '{roster}'는 포즈 팩을 쓰므로 포즈를 편집할 수 없습니다. 팩 파일의 새 버전을 만들어 고치세요."
        )


def roster_has_pack(roster: Optional[str], projects_dir: Optional[Path] = None) -> bool:
    """작품 폴더에 pose_pack.json이 있는지(팩 작품인지) 확인한다. 내용 검증은 하지 않는다."""
    if not roster:
        return False
    if projects_dir is None:
        from plepa_engine.config import PROJECTS_DIR

        projects_dir = PROJECTS_DIR
    return (Path(projects_dir) / roster / PIN_FILE_NAME).is_file()


def _read_json(path: Path) -> Dict[str, Any]:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise PosePackError(f"JSON을 읽을 수 없습니다: {path} ({exc})") from exc
    if not isinstance(data, dict):
        raise PosePackError(f"최상위가 객체가 아닙니다: {path}")
    return data
