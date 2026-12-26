"""OC LoRA 학습 데이터셋 준비 CLI: WD14 일반 태그 필터링 + 외형/의상 분리 캡션 + 품질 점검."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lora_tools.caption_rules import (  # noqa: E402
    detect_outfit_concentration,
    load_character_config,
    load_general_tag_set,
    separate_caption,
)
from lora_tools.dataset_checks import (  # noqa: E402
    ensure_outside_repo,
    inspect_images,
    list_dataset_images,
    write_kohya_dataset_atomic,
)


def prepare_dataset(
    *,
    input_dir: Path,
    char_config_path: Path,
    out_dir: Path,
    repeats: int = 10,
    threshold: float = 0.35,
    dry_run: bool = False,
    repo_root: Path = REPO_ROOT,
    read_tags_fn: Optional[Callable[[Path], Dict[str, float]]] = None,
    general_tags: Optional[Set[str]] = None,
) -> Dict[str, Any]:
    """입력 폴더의 이미지를 점검하고 외형/의상 분리 캡션을 생성(또는 미리보기)합니다."""
    if not (0.05 <= threshold <= 0.95):
        raise ValueError(f"threshold 범위 오류(0.05~0.95): {threshold}")
    safe_out = ensure_outside_repo(out_dir, repo_root, "데이터셋 출력 경로")
    char_cfg = load_character_config(char_config_path)
    images = list_dataset_images(input_dir)
    img_report = inspect_images(images)

    if read_tags_fn is None:
        from plepa_engine.qa_tags import read_tags as _default_read_tags

        read_tags_fn = _default_read_tags
    g_tags = general_tags if general_tags is not None else load_general_tag_set()

    entries: List[Tuple[Path, str]] = []
    preview: List[Dict[str, Any]] = []
    kept_lists: List[List[str]] = []
    appearance_warnings: Set[str] = set()

    for img_path in images:
        scores = read_tags_fn(img_path)
        res = separate_caption(scores, char_cfg, threshold=threshold, general_tags=g_tags)
        entries.append((img_path, res["caption"]))
        kept_lists.append(res["kept_tags"])
        appearance_warnings.update(res["appearance_warnings"])
        preview.append(
            {
                "file": img_path.name,
                "caption": res["caption"],
                "stripped_count": len(res["stripped_tags"]),
                "filtered_non_general_count": len(res["filtered_non_general"]),
                "appearance_warnings": res["appearance_warnings"],
            }
        )

    outfit_warnings = detect_outfit_concentration(kept_lists, watch_tags=char_cfg.get("outfit_tags_to_watch"))
    warnings = list(img_report["warnings"]) + list(outfit_warnings)
    if appearance_warnings:
        warnings.append(f"제거 목록에 없는 외형 태그 감지: {', '.join(sorted(appearance_warnings))}")

    summary: Dict[str, Any] = {
        "character": char_cfg["name"],
        "trigger_token": char_cfg["trigger_token"],
        "repeats": repeats,
        "threshold": threshold,
        "dry_run": dry_run,
        "image_count": len(images),
        "buckets": img_report["buckets"],
        "duplicates": img_report["duplicates"],
        "warnings": warnings,
        "preview": preview,
    }
    if not dry_run:
        if not images:
            raise ValueError("저장할 이미지가 0장입니다.")
        subset_dir = write_kohya_dataset_atomic(
            out_dir=safe_out,
            repo_root=repo_root,
            repeats=repeats,
            trigger_token=char_cfg["trigger_token"],
            entries=entries,
            summary=summary,
        )
        summary["subset_dir"] = str(subset_dir)
    return summary


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description="OC LoRA 데이터셋 준비 및 외형/의상 분리 캡션 도구")
    ap.add_argument("--input-dir", type=Path, required=True, help="선별된 솔로 이미지 폴더 경로")
    ap.add_argument("--char-config", type=Path, required=True, help="캐릭터 캡션 분리 JSON 경로")
    ap.add_argument("--out-dir", type=Path, required=True, help="저장소 밖 출력 폴더 경로")
    ap.add_argument("--repeats", type=int, default=10, help="Kohya 반복 횟수 (기본: 10)")
    ap.add_argument("--threshold", type=float, default=0.35, help="WD14 태그 임계값 (기본: 0.35)")
    ap.add_argument("--dry-run", action="store_true", help="파일 복사 없이 캡션 미리보기·경고만 출력")
    return ap


def main() -> None:
    args = build_parser().parse_args()
    summary = prepare_dataset(
        input_dir=args.input_dir,
        char_config_path=args.char_config,
        out_dir=args.out_dir,
        repeats=args.repeats,
        threshold=args.threshold,
        dry_run=args.dry_run,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
