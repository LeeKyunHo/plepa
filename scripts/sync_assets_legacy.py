"""새 이미지를 projects/<roster>/assets/ 에 안전하게 반영하고, 겹치는 기존 파일은 _legacy/<보낸날짜>/ 로 이동하는 공용 도구.

규칙:
1. 경로가 겹치고 내용(SHA-256)이 다른 기존 파일만 `assets/_legacy/<YYYY-MM-DD>/<상대경로>`로 먼저 이동(Move)합니다.
   - 날짜는 파일 생성일이 아니라 **레거시로 보낸 날(실행 당일 또는 --date)** 기준입니다.
   - 같은 날 동일 파일이 이미 `_legacy/<YYYY-MM-DD>/`에 있으면 덮어쓰지 않고 `_2`, `_3` 접미사를 붙입니다.
2. 내용이 완전히 같은(SHA-256 동일) 파일은 재실행 시 불필요하게 레거시로 가지 않도록 건너뜁니다.
3. `*_origin/` 및 `_legacy/` 경로는 절대 건드리지 않습니다.
4. 새 이미지는 빈 자리에만 `shutil.copy2`로 복사합니다.

사용 예:
  python scripts/sync_assets_legacy.py --src agent_runs/<스테이징>/<로스터> --dst projects/<로스터>/assets --dry-run
  python scripts/sync_assets_legacy.py --src agent_runs/<스테이징>/<로스터> --dst projects/<로스터>/assets --log-out agent_runs/<스테이징>/legacy_sync_log.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import shutil
from pathlib import Path
from typing import Dict, List, Sequence

DEFAULT_EXTS = (".webp", ".png", ".jpg", ".jpeg")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def unique_legacy_dest(base: Path) -> Path:
    if not base.exists():
        return base
    stem, suffix = base.stem, base.suffix
    idx = 2
    while True:
        cand = base.with_name(f"{stem}_{idx}{suffix}")
        if not cand.exists():
            return cand
        idx += 1


def is_protected_rel(rel: Path) -> bool:
    return "_legacy" in rel.parts or any(part.endswith("_origin") for part in rel.parts)


def sync_assets_with_legacy(
    src_root: Path,
    dst_root: Path,
    *,
    archive_date: str | None = None,
    dry_run: bool = False,
    extensions: Sequence[str] = DEFAULT_EXTS,
) -> Dict[str, object]:
    """src_root의 이미지를 dst_root로 반영하고, 변경되는 기존 파일은 _legacy/<날짜>/ 로 이동한다."""
    src_root = src_root.resolve()
    dst_root = dst_root.resolve()
    date_str = archive_date or dt.date.today().isoformat()
    legacy_root = dst_root / "_legacy" / date_str
    ext_set = {e.lower() for e in extensions}

    src_files = sorted(
        p for p in src_root.rglob("*")
        if p.is_file() and p.suffix.lower() in ext_set and not is_protected_rel(p.relative_to(src_root))
    )

    moved: List[Dict[str, str]] = []
    added: List[str] = []
    identical: List[str] = []

    for src in src_files:
        rel = src.relative_to(src_root)
        target = dst_root / rel
        if target.exists():
            if sha256_file(src) == sha256_file(target):
                identical.append(rel.as_posix())
                continue
            legacy_dst = unique_legacy_dest(legacy_root / rel)
            moved.append({"rel": rel.as_posix(), "legacy": legacy_dst.relative_to(dst_root).as_posix()})
            if not dry_run:
                legacy_dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(target), str(legacy_dst))
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(src), str(target))
        else:
            added.append(rel.as_posix())
            if not dry_run:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(str(src), str(target))

    return {
        "mode": "dry-run" if dry_run else "applied",
        "date": date_str,
        "src": str(src_root),
        "dst": str(dst_root),
        "legacy_root": str(legacy_root),
        "total_src": len(src_files),
        "moved_to_legacy_and_replaced": len(moved),
        "newly_added": len(added),
        "skipped_identical": len(identical),
        "moved_items": moved,
        "added_items": added,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="겹치는 기존 에셋을 _legacy/<보낸날짜>/ 로 이동한 뒤 새 이미지를 반영합니다."
    )
    parser.add_argument("--src", type=Path, required=True, help="새 이미지 루트 폴더")
    parser.add_argument("--dst", type=Path, required=True, help="대상 projects/<roster>/assets 폴더")
    parser.add_argument("--date", type=str, default=None, help="레거시 이동 날짜 YYYY-MM-DD (기본: 실행 당일)")
    parser.add_argument("--dry-run", action="store_true", help="실제 이동·복사 없이 집계만 출력")
    parser.add_argument("--log-out", type=Path, default=None, help="작업 로그 JSON 저장 경로")
    args = parser.parse_args(argv)

    summary = sync_assets_with_legacy(args.src, args.dst, archive_date=args.date, dry_run=args.dry_run)
    print(
        f"[{'DRY-RUN' if args.dry_run else 'APPLIED'}] date={summary['date']} "
        f"total={summary['total_src']} moved_to_legacy={summary['moved_to_legacy_and_replaced']} "
        f"added={summary['newly_added']} identical={summary['skipped_identical']}"
    )
    if args.log_out is not None:
        args.log_out.parent.mkdir(parents=True, exist_ok=True)
        args.log_out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"LOG SAVED: {args.log_out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
