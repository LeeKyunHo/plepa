"""얼굴 점 도구: 직접 찍은 자리를 재고(measure), 이미 뽑은 그림에 미리 찍어 봅니다(preview). 원본은 바꾸지 않습니다.

measure: python scripts/face_mole_tool.py measure --images 폴더 --coords 좌표.json --key eye --at right_eye
preview: python scripts/face_mole_tool.py preview --images 폴더 --mole right_eye --out 표.png
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from pathlib import Path
from typing import Any, List

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plepa_engine.face_mole import add_marks, find_face, measure_offset, parse_marks  # noqa: E402

EXTS = {".webp", ".png", ".jpg", ".jpeg"}
CELL = 400


def parse_mole_arg(text: str) -> Any:
    """`right_eye,left_mouth` 같은 이름 목록이나 JSON을 받습니다."""
    text = text.strip()
    return json.loads(text) if text[:1] in "[{" else [t.strip() for t in text.split(",") if t.strip()]


def measure(args: argparse.Namespace) -> int:
    """좌표 파일의 점을 얼굴 기준 비율로 바꿔 중앙값을 출력합니다."""
    raw = json.loads(Path(args.coords).read_text(encoding="utf-8"))
    coords = raw.get("coords", raw)
    mark = parse_marks(args.at)[0]
    values: List[tuple] = []
    for name, points in coords.items():
        path = Path(args.images) / name
        point = points.get(args.key) if isinstance(points, dict) else points
        if point is None or not path.exists():
            print(f"{name}: 건너뜀 (좌표나 그림 없음)")
            continue
        with Image.open(path) as src:
            _, eyes, reason = find_face(src.convert("RGB"))
        offset = None if reason else measure_offset(eyes, mark, tuple(point))
        if offset is None:
            print(f"{name}: 건너뜀 ({reason or '두 눈이 또렷하지 않음'})")
            continue
        values.append(offset)
        print(f"{name}: out {offset[0]:.2f}, down {offset[1]:.2f}")
    if not values:
        print("잰 값이 없습니다.")
        return 1
    out, down = (round(statistics.median(v[i] for v in values), 2) for i in (0, 1))
    print(f"\n{len(values)}장 중앙값. 캐릭터 JSON에 넣을 값:")
    print('"face_mole": ' + json.dumps({"at": mark.name, "out": out, "down": down}))
    return 0


def preview(args: argparse.Namespace) -> int:
    """폴더의 그림에 점을 찍어 얼굴만 확대한 비교표를 만듭니다."""
    marks = parse_marks(parse_mole_arg(args.mole))
    files = sorted(p for p in Path(args.images).rglob("*") if p.suffix.lower() in EXTS)[: args.limit]
    if not files:
        print("그림이 없습니다.")
        return 1
    cols = min(5, len(files))
    sheet = Image.new("RGB", (cols * CELL, -(-len(files) // cols) * CELL), "white")
    for n, path in enumerate(files):
        with Image.open(path) as src:
            img = src.convert("RGB")
        out, done, skipped = add_marks(img, marks)
        print(f"{path.name}: 찍음 {done or '-'} / 생략 {skipped or '-'}")
        face, _, _ = find_face(img)
        if face:
            half = max(face[2] - face[0], face[3] - face[1]) / 2 + 10
            cx, cy = (face[0] + face[2]) / 2, (face[1] + face[3]) / 2
            out = out.crop(tuple(int(v) for v in (cx - half, cy - half, cx + half, cy + half)))
            out = out.resize((CELL - 4, CELL - 4), Image.LANCZOS)
        else:
            out.thumbnail((CELL - 4, CELL - 4))
        ImageDraw.Draw(out).text((5, 5), str(n + 1), fill="red", font_size=26)
        sheet.paste(out, (n % cols * CELL, n // cols * CELL))
    sheet.save(args.out)
    print(f"저장: {args.out}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="얼굴 점 위치 재기와 미리보기")
    sub = parser.add_subparsers(dest="command", required=True)
    m = sub.add_parser("measure", help="직접 찍은 좌표에서 위치 값 구하기")
    m.add_argument("--images", required=True)
    m.add_argument("--coords", required=True, help='{"파일명": {"eye": [x, y]}} 또는 {"coords": {...}}')
    m.add_argument("--key", default="eye", help="좌표 파일 안의 점 이름")
    m.add_argument("--at", default="right_eye", help="기준으로 삼을 위치 이름")
    m.set_defaults(func=measure)
    p = sub.add_parser("preview", help="이미 뽑은 그림에 찍어 보기")
    p.add_argument("--images", required=True)
    p.add_argument("--mole", required=True, help="right_eye,left_mouth 또는 JSON")
    p.add_argument("--out", required=True)
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=preview)
    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
