"""
plepa_engine.services.asset_scope
갤러리·누락 계산·다시 뽑기가 함께 쓰는 규칙: 빼야 할 보관 폴더, 그림 파일 이름에서 상대 캐릭터 읽기.

2~3인 그림의 상대는 생성 기록에 없고 파일 이름(`kar_P14_이름_with_mob_xia.webp`)에만 남습니다.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
import re
import shutil
from typing import Any, Iterable, List, Optional, Tuple

from plepa_engine.anima_pairs import DEFAULT_PARTNER_PREFIX, PAIR_SECTION, load_pair_entries, resolve_cast, resolve_co_chars
from plepa_engine.services.asset_label_match import normalize_label

ARCHIVE_FOLDERS = frozenset({"_legacy", "_trash", "_origin", "legacy_backups"})
NEED_PARTNER_MESSAGE = "상대 캐릭터를 입력하세요"

_WITH = "_with_"
_FILE_SUFFIX_RE = re.compile(r"(?:_censored|_4k)+$", re.IGNORECASE)


def is_archive_folder(name: str) -> bool:
    """옛 그림 보관(`_legacy`), 휴지통, 손질 전 원본(`*_origin`) 폴더인지 확인한다."""
    return name in ARCHIVE_FOLDERS or name.endswith("_origin")


def is_archived(rel_parts: Iterable[str]) -> bool:
    """assets 폴더 기준 상대 경로 조각에 보관 폴더가 들어 있는지 확인한다(마지막 조각은 파일 이름)."""
    return any(is_archive_folder(part) for part in list(rel_parts)[:-1])


def list_live_files(folder: Path, pattern: str) -> List[Path]:
    """folder 아래에서 pattern에 맞는 파일을 보관 폴더를 빼고 이름순으로 돌려준다."""
    return [f for f in sorted(folder.rglob(pattern)) if f.is_file() and not is_archived(f.relative_to(folder).parts)]


def archive_origin(path: Path) -> Optional[Path]:
    """옛 `_origin` 보관본을 `assets/_legacy/<오늘>/` 아래 같은 경로로 옮긴다. 같은 이름이 있으면 `_2`, `_3`을 붙인다."""
    if not path.is_file():
        return None
    origin_root = next((p for p in path.parents if p.name.endswith("_origin")), path.parent)
    assets = origin_root.parent
    base = assets / "_legacy" / date.today().isoformat() / path.relative_to(assets)
    target, n = base, 2
    while target.exists():
        target, n = base.with_name(f"{base.stem}_{n}{base.suffix}"), n + 1
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(path), str(target))
    return target


def co_char_from_file_name(file_name: str, known_prefixes: Iterable[str]) -> Optional[str]:
    """파일 이름 뒤 `_with_<상대>`를 `--co-char` 값(쉼표 나열)으로 바꾼다. 상대가 적혀 있지 않으면 None."""
    stem = _FILE_SUFFIX_RE.sub("", Path(file_name).stem)
    if _WITH not in stem:
        return None
    parts = [p for p in stem.rsplit(_WITH, 1)[1].split("_") if p]
    known = {str(p) for p in known_prefixes} | {DEFAULT_PARTNER_PREFIX}
    people: List[str] = []
    while parts:
        # 이름에 밑줄이 든 캐릭터(ykn_1st)가 있으므로 가장 길게 맞는 이름부터 찾는다.
        size = next((n for n in range(len(parts), 0, -1) if "_".join(parts[:n]) in known), 1)
        people.append("_".join(parts[:size]))
        parts = parts[size:]
    return ",".join(people) or None


def stored_pair_label(prefix: str, pose: Any, file_label: str, folder: Path) -> str:
    """이미 있는 2~3인 그림을 덮어쓰도록 그 파일의 이름표를 돌려준다. 없으면 file_label 그대로.

    문장부호와 밑줄 차이는 무시한다. 상대가 기본 상대역뿐이면 상대 이름 없이 저장된 그림(`hru_P05_손잡고_걷기`)도 같은 그림으로 본다.
    """
    labels = [file_label]
    if all(p == DEFAULT_PARTNER_PREFIX for p in file_label[len(f"{pose.label} with"):].split()):
        labels.append(pose.label)
    stored = {}
    for path in sorted(folder.glob(f"{prefix}_{pose.code}_*.webp")):
        if not _FILE_SUFFIX_RE.search(path.stem):
            text = path.stem[len(f"{prefix}_{pose.code}_"):]
            stored.setdefault(normalize_label(text), text)
    return next((stored[key] for key in map(normalize_label, labels) if key in stored), file_label)


def pair_reroll_cast(roster: str, prefix: str, code: str, file_name: Optional[str], char_svc: Any) -> Tuple[Optional[str], str]:
    """2~3인 그림을 다시 뽑을 때 쓸 (상대 값, 뽑을 수 없는 이유). 2~3인 포즈가 아니면 (None, "")."""
    pose = load_pair_entries().get(str(code).strip().upper())
    if pose is None:
        return None, ""
    known = [c.prefix for _, c, _ in char_svc.list_characters(roster=roster)]
    co_char = co_char_from_file_name(file_name or "", known)
    try:
        char = char_svc.resolve_characters(prefix, roster=roster)[0][0]
        cast, _ = resolve_cast(char, resolve_co_chars(co_char, char_svc, roster), pose)
    except ValueError as exc:
        return co_char, f"원래 그림의 상대 캐릭터를 찾을 수 없습니다: {exc}"
    if cast is None:
        return co_char, f"{NEED_PARTNER_MESSAGE}: #{code}은(는) 상대가 있어야 하는데 파일 이름에 상대가 없습니다. 생성 화면에서 상대를 적어 새로 뽑으세요."
    return co_char, ""


def confirmed_pair_entries(made_codes: Iterable[str]) -> dict:
    """팩 작품의 누락 계산에 넣을 2~3인 포즈: 이 작품에서 이미 만들었고 포즈 자료의 상태가 확인 완료(ok)인 것."""
    made = set(made_codes)
    return {
        code: pose for code, pose in load_pair_entries().items()
        if code in made and pose.section == PAIR_SECTION and pose.flags["anima_pair"].get("status") == "ok"
    }
