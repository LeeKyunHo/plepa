"""
plepa_engine.services.censor_tags
보이지 않는 검열 태그(`.censor_tags.json`) 인덱스 및 자동 검열 상태 분류기.

파일 이름이나 일반 갤러리 화면을 어지럽히지 않고, 로스터의 `assets/.censor_tags.json` 숨김 파일과
포즈 팩 `censor: "required"` 및 `*_origin/` 원본 짝을 결합해 다음을 판별합니다:
- `applied` : 검열 대상이며 `*_origin/` 원본과 내용(SHA-256)이 다른 실제 검열 완료본
- `pending` : 검열 대상이지만 원본과 동일하거나 아직 검열본이 적용되지 않은 확인 필요본
- `exempt`  : 검열 비대상 (일반·착의 등)

1인·2인(`{char}/02_h_scenes/`)과 3P(`trio/{duo}/`)를 모두 통합 지원합니다.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from plepa_engine.config import PROJECTS_DIR
from plepa_engine.services.asset_scope import is_archived

TAGS_FILENAME = ".censor_tags.json"
_HASH_CACHE: Dict[Tuple[str, int, int], str] = {}
_CODE_RE = re.compile(r"^[a-z0-9]+_([A-Za-z]\d{2,3}|\d{3})(?:_|\.)")
_TRIO_TARGET_KEYWORDS = ("더블펠라", "더블펠라절정", "더블파이즈리")
_TRIO_OTO_WAIT_KEYWORDS = ("유혹대기",)


def _sha256_cached(path: Path) -> str:
    st = path.stat()
    key = (str(path), st.st_mtime_ns, st.st_size)
    cached = _HASH_CACHE.get(key)
    if cached is not None:
        return cached
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    digest = h.hexdigest()
    _HASH_CACHE[key] = digest
    return digest


def _load_pack_censor_required_codes(roster: str) -> Set[str]:
    """로스터 포즈 팩에 정의된 `censor == "required"` 코드 집합을 반환합니다."""
    pack_path = PROJECTS_DIR.parent / "data" / "pose_packs" / roster / "v1.json"
    if not pack_path.is_file():
        return set()
    try:
        data = json.loads(pack_path.read_text(encoding="utf-8"))
        poses = data.get("poses") or {}
        return {str(k) for k, v in poses.items() if isinstance(v, dict) and v.get("censor") == "required"}
    except Exception:
        return set()


def _origin_path_for_live(assets_root: Path, live_path: Path) -> Optional[Path]:
    """활성 이미지(`assets/{prefix}/{sub}/{file}`)에 대응하는 `_origin` 경로를 반환합니다."""
    try:
        rel = live_path.relative_to(assets_root)
    except ValueError:
        return None
    parts = rel.parts
    if len(parts) < 2:
        return None
    cand = assets_root / f"{parts[0]}_origin" / Path(*parts[1:])
    return cand if cand.is_file() else None


def _is_trio_censor_target(rel_parts: Tuple[str, ...], file_stem: str) -> bool:
    if any(kw in file_stem for kw in _TRIO_TARGET_KEYWORDS):
        return True
    if len(rel_parts) >= 2 and rel_parts[1] == "hru_sra" and any(kw in file_stem for kw in _TRIO_OTO_WAIT_KEYWORDS):
        return True
    return False


def load_hidden_censor_tags(roster: str) -> Dict[str, Dict[str, Any]]:
    """`assets/.censor_tags.json` 숨김 태그 인덱스를 읽습니다. 없으면 빈 dict."""
    idx_path = PROJECTS_DIR / roster / "assets" / TAGS_FILENAME
    if not idx_path.is_file():
        return {}
    try:
        raw = json.loads(idx_path.read_text(encoding="utf-8"))
        entries = raw.get("tags") if isinstance(raw, dict) else None
        return entries if isinstance(entries, dict) else {}
    except Exception:
        return {}


def scan_censor_items(roster: str) -> List[Dict[str, Any]]:
    """로스터 내 검열 대상(적용 완료 + 미검열 확인 필요) 이미지를 전수 수집합니다."""
    assets_root = PROJECTS_DIR / roster / "assets"
    if not assets_root.is_dir():
        return []
    req_codes = _load_pack_censor_required_codes(roster)
    hidden_tags = load_hidden_censor_tags(roster)

    items: List[Dict[str, Any]] = []
    for path in sorted(assets_root.rglob("*.webp")):
        if not path.is_file():
            continue
        rel = path.relative_to(assets_root)
        if is_archived(rel.parts):
            continue
        rel_posix = rel.as_posix()
        top = rel.parts[0]
        is_trio = (top == "trio")
        tag_meta = hidden_tags.get(rel_posix) or {}

        code = ""
        m = _CODE_RE.match(path.name)
        if m:
            code = m.group(1).upper()

        origin_path = _origin_path_for_live(assets_root, path)
        has_origin = origin_path is not None

        explicit_req = bool(tag_meta.get("censor_required"))
        pack_req = bool(code and code in req_codes)
        trio_req = is_trio and _is_trio_censor_target(rel.parts, path.stem)
        is_target = explicit_req or pack_req or trio_req or has_origin
        if not is_target:
            continue

        censor_applied = False
        if has_origin and origin_path is not None:
            try:
                censor_applied = (_sha256_cached(path) != _sha256_cached(origin_path))
            except OSError:
                censor_applied = False

        status = "applied" if censor_applied else "pending"
        items.append({
            "path": path,
            "rel": rel_posix,
            "name": path.name,
            "group": rel.parts[1] if (is_trio and len(rel.parts) >= 3) else top,
            "scope": "trio" if is_trio else "solo",
            "code": code,
            "has_origin": has_origin,
            "origin_path": origin_path,
            "censor_applied": censor_applied,
            "status": status,
        })
    return items


def build_censor_tags_index(roster: str) -> Dict[str, Any]:
    """보이지 않는 `assets/.censor_tags.json` 태그 인덱스를 생성·저장하고 요약을 반환합니다."""
    assets_root = PROJECTS_DIR / roster / "assets"
    assets_root.mkdir(parents=True, exist_ok=True)
    items = scan_censor_items(roster)
    tags_map = {
        it["rel"]: {
            "censor_required": True,
            "scope": it["scope"],
            "group": it["group"],
            "code": it["code"],
            "status": it["status"],
            "has_origin": it["has_origin"],
        }
        for it in items
    }
    payload = {
        "version": 1,
        "roster": roster,
        "total_targets": len(items),
        "applied_count": sum(1 for x in items if x["status"] == "applied"),
        "pending_count": sum(1 for x in items if x["status"] == "pending"),
        "tags": tags_map,
    }
    (assets_root / TAGS_FILENAME).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return {k: v for k, v in payload.items() if k != "tags"}
