"""
scripts/review_sheet.py
생성한 그림을 4장씩 묶어 전체 모습과 크게 자른 얼굴·손을 한 장에 담습니다. 판정할 때 여는 그림 수를 줄입니다.

  python scripts/review_sheet.py agent_runs/20261231_kar            폴더 안의 그림을 모두 묶습니다
  python scripts/review_sheet.py agent_runs/20261231_kar --limit 16 --skip 16   17~32번째만 묶습니다

결과는 <폴더>/_sheets/sheet_001.jpg부터 저장하고 index.md에 어느 시트에 어떤 그림이 있는지 적습니다.
원본은 바꾸지 않습니다. 얼굴이나 손을 못 찾으면 그 칸에 "못 찾음"이라고 적으므로 원본을 직접 봅니다.
시트는 훑어보는 용도입니다. 이상해 보이는 그림은 원본을 열어 확인합니다.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFont

Box = Tuple[float, float, float, float]
Detector = Callable[[Image.Image], Sequence[Tuple[Box, str, float]]]

SHEET_DIR = "_sheets"
EXTENSIONS = {".webp", ".png", ".jpg", ".jpeg"}
PER_SHEET = 4
CELL_W, FULL_H, CROP_H, LABEL_H = 384, 560, 384, 40
FACE_SCORE, HAND_SCORE = 0.35, 0.45
MAX_FACES, MAX_HANDS = 3, 4


def find_images(folder: Path) -> List[Path]:
    """폴더 아래 그림을 이름순으로 찾습니다. 이미 만든 시트는 뺍니다."""
    return sorted(
        p for p in folder.rglob("*")
        if p.suffix.lower() in EXTENSIONS and SHEET_DIR not in p.relative_to(folder).parts
    )


def read_seeds(images: Sequence[Path]) -> Dict[Path, Any]:
    """그림 옆 `_batch_manifest.json`에서 시드를 읽습니다."""
    seeds: Dict[Path, Any] = {}
    for folder in {p.parent for p in images}:
        manifest = folder / "_batch_manifest.json"
        if not manifest.is_file():
            continue
        for item in json.loads(manifest.read_text(encoding="utf-8")).get("items", []):
            if item.get("output_filename"):
                seeds[folder / item["output_filename"]] = item.get("seed")
    return seeds


def crop_square(img: Image.Image, box: Box, margin: float) -> Image.Image:
    """상자 둘레에 여유를 두고 정사각형으로 자릅니다. 그림 밖으로는 나가지 않습니다."""
    side = min(max(box[2] - box[0], box[3] - box[1]) * (1 + margin * 2), img.width, img.height)
    left = min(max((box[0] + box[2]) / 2 - side / 2, 0), img.width - side)
    top = min(max((box[1] + box[3]) / 2 - side / 2, 0), img.height - side)
    return img.crop((round(left), round(top), round(left + side), round(top + side)))


def _font(size: int) -> ImageFont.ImageFont:
    for name in ("malgun.ttf", "NotoSansCJK-Regular.ttc"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def tile(crops: Sequence[Image.Image], missing: str) -> Image.Image:
    """자른 조각을 한 칸에 담습니다. 한 개면 크게, 여러 개면 2x2로 넣습니다."""
    cell = Image.new("RGB", (CELL_W, CROP_H), "#dddddd")
    if not crops:
        ImageDraw.Draw(cell).text((12, 12), missing, fill="#c00000", font=_font(22))
        return cell
    per_row = 1 if len(crops) == 1 else 2
    size = CELL_W // per_row
    for i, crop in enumerate(crops[: per_row * per_row]):
        cell.paste(crop.resize((size, size), Image.LANCZOS), (i % per_row * size, i // per_row * size))
    return cell


def _best(found: Sequence[Tuple[Box, str, float]], score: float, limit: int) -> List[Box]:
    kept = sorted((f for f in found if f[2] >= score), key=lambda f: -f[2])[:limit]
    return sorted((f[0] for f in kept), key=lambda b: b[0])


def build_column(path: Path, label: str, faces: Detector, hands: Detector) -> Tuple[Image.Image, int, int]:
    """그림 한 장의 세로 칸(이름, 전체, 얼굴, 손)과 찾은 얼굴·손 수를 돌려줍니다."""
    with Image.open(path) as raw:
        img = raw.convert("RGB")
    face_boxes = _best(faces(img), FACE_SCORE, MAX_FACES)
    hand_boxes = _best(hands(img), HAND_SCORE, MAX_HANDS)
    column = Image.new("RGB", (CELL_W, LABEL_H + FULL_H + CROP_H * 2), "white")
    ImageDraw.Draw(column).text((6, 8), label, fill="black", font=_font(17))
    full = img.copy()
    full.thumbnail((CELL_W, FULL_H), Image.LANCZOS)
    column.paste(full, ((CELL_W - full.width) // 2, LABEL_H))
    column.paste(tile([crop_square(img, b, 0.35) for b in face_boxes], "얼굴 못 찾음"), (0, LABEL_H + FULL_H))
    column.paste(tile([crop_square(img, b, 0.45) for b in hand_boxes], "손 못 찾음"), (0, LABEL_H + FULL_H + CROP_H))
    return column, len(face_boxes), len(hand_boxes)


def build_sheets(folder: Path, images: Sequence[Path], start: int, faces: Detector, hands: Detector) -> List[Path]:
    """그림을 4장씩 묶어 저장하고 만든 시트 경로를 돌려줍니다. start는 전체에서 몇 번째 그림부터인지입니다."""
    out = folder / SHEET_DIR
    out.mkdir(exist_ok=True)
    seeds = read_seeds(images)
    made: List[Path] = []
    rows: List[str] = []
    for first in range(0, len(images), PER_SHEET):
        group = images[first: first + PER_SHEET]
        sheet = Image.new("RGB", (CELL_W * len(group), LABEL_H + FULL_H + CROP_H * 2), "white")
        target = out / f"sheet_{(start + first) // PER_SHEET + 1:03d}.jpg"
        for i, path in enumerate(group):
            number = start + first + i + 1
            column, n_face, n_hand = build_column(path, f"{number}. {path.stem}"[:34], faces, hands)
            sheet.paste(column, (i * CELL_W, 0))
            name = path.relative_to(folder).as_posix()
            rows.append(f"| {number} | {target.name} | {name} | {seeds.get(path, '-')} | {n_face} | {n_hand} |")
        sheet.save(target, quality=92)
        made.append(target)
    head = "| 번호 | 시트 | 그림 | 시드 | 얼굴 | 손 |\n|---|---|---|---|---|---|\n"
    index = out / ("index.md" if start == 0 else f"index_{start + 1:03d}.md")
    index.write_text(head + "\n".join(rows) + "\n", encoding="utf-8")
    return made


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="생성한 그림을 4장씩 묶어 얼굴·손과 함께 보여 주는 시트를 만듭니다.")
    parser.add_argument("folder", type=Path)
    parser.add_argument("--skip", type=int, default=0, help="앞에서 건너뛸 장수 (4의 배수)")
    parser.add_argument("--limit", type=int, default=0, help="묶을 장수 (0이면 끝까지)")
    args = parser.parse_args(argv)
    if args.skip < 0 or args.limit < 0 or args.skip % PER_SHEET:
        parser.error("--skip은 0 이상의 4의 배수, --limit은 0 이상이어야 합니다.")
    if not args.folder.is_dir():
        parser.error(f"폴더가 없습니다: {args.folder}")
    images = find_images(args.folder)
    images = images[args.skip: args.skip + args.limit if args.limit else None]
    if not images:
        print("묶을 그림이 없습니다.")
        return 1
    from imgutils.detect import detect_faces, detect_hands

    made = build_sheets(args.folder, images, args.skip, detect_faces, detect_hands)
    print(f"그림 {len(images)}장을 시트 {len(made)}장으로 묶었습니다: {args.folder / SHEET_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
