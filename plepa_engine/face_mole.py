"""완성된 그림에서 두 눈을 찾아 얼굴의 정해진 자리에 점을 찍습니다.

LoRA나 문구만으로는 점이 반대쪽으로 가거나 두 개로 늘어나서, 캐릭터 JSON에 `face_mole`이 있으면 생성 뒤에 찍습니다.
두 눈으로 얼굴의 기울기와 크기를 알아내므로 위치는 `PRESETS`에 값만 더하면 늘릴 수 있습니다.
설정 방법과 새 위치를 재는 법은 docs/애니마/점_후처리_가이드.md에 있습니다.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from PIL import Image, ImageColor, ImageDraw

Box = Tuple[float, float, float, float]
Point = Tuple[float, float]

# 이름: (기준점, 바깥쪽 거리, 아래쪽 거리). 좌우는 캐릭터 기준이라 정면 그림에서 right는 화면 왼쪽.
# 기준점 eye는 그쪽 눈 중심에서 눈 폭 단위, face는 두 눈 사이 가운데에서 두 눈 사이 거리 단위.
PRESETS = {
    "eye": ("eye", 0.32, 0.37),  # 직접 찍은 16장에서 잰 중앙값
    "cheek": ("eye", 0.10, 0.85),
    "mouth": ("face", 0.24, 0.74),
}
SIDES = {"right": -1.0, "left": 1.0}
DEFAULT_COLOR = "#3e2222"
RADIUS_PER_FACE = 2.2 / 250
MIN_RADIUS = 1.3
MOLE_ALPHA = 0.88
MAX_TILT_DEG = 50.0
MIN_FACE_WIDTH = 70
MIN_EYE_RATIO = 0.45  # 두 눈 폭 비율. 이보다 작으면 옆얼굴로 봄
SKIN_TOLERANCE = 110.0  # 홍조가 짙은 볼까지 통과하는 값
HUE_TOLERANCE = 45.0  # 볼보다 파랗거나 보랏빛이면 머리카락으로 봄
_SS = 4


@dataclass(frozen=True)
class Mark:
    """점 하나. name은 `right_eye`처럼 좌우와 위치를 합친 이름입니다."""

    name: str
    side: str
    anchor: str
    out: float
    down: float
    size: float = 1.0
    color: Tuple[int, int, int] = (62, 34, 34)


def _parse_one(raw: Any) -> Mark:
    spec = {"at": raw} if isinstance(raw, str) else raw
    if not isinstance(spec, dict):
        raise ValueError(f"face_mole 항목은 이름이나 객체여야 합니다: {raw!r}")
    unknown = set(spec) - {"at", "out", "down", "size", "color"}
    if unknown:
        raise ValueError(f"face_mole에서 모르는 항목: {', '.join(sorted(map(str, unknown)))}")
    name = str(spec.get("at") or "").strip().lower()
    name = f"{name}_eye" if name in SIDES else name
    side, _, place = name.partition("_")
    if side not in SIDES or place not in PRESETS:
        choices = ", ".join(f"{s}_{p}" for p in PRESETS for s in SIDES)
        raise ValueError(f"face_mole 위치 '{name}'을(를) 모릅니다. 쓸 수 있는 값: {choices}")
    anchor, out, down = PRESETS[place]
    size = float(spec.get("size", 1.0))
    if not 0.3 <= size <= 4.0:
        raise ValueError("face_mole size는 0.3~4.0이어야 합니다")
    color = ImageColor.getrgb(str(spec.get("color") or DEFAULT_COLOR))[:3]
    return Mark(name, side, anchor, float(spec.get("out", out)), float(spec.get("down", down)), size, color)


def parse_marks(value: Any) -> List[Mark]:
    """캐릭터 JSON의 `face_mole`(이름, 객체, 또는 그 목록)을 점 목록으로 바꿉니다. 잘못된 값은 ValueError입니다."""
    if not value:
        return []
    return [_parse_one(v) for v in (value if isinstance(value, list) else [value])]


def _frame(eyes: Sequence[Box], side: str, anchor: str) -> Optional[Tuple[Point, float, float]]:
    """(기준점, 길이 단위, 기울기)를 구합니다. 고개가 많이 누웠거나 옆얼굴이면 None입니다."""
    if len(eyes) != 2:
        return None
    pair = sorted(eyes, key=lambda b: b[0] + b[2])
    widths = [b[2] - b[0] for b in pair]
    if min(widths) <= 0 or min(widths) / max(widths) < MIN_EYE_RATIO:
        return None
    a, b = [((e[0] + e[2]) / 2, (e[1] + e[3]) / 2) for e in pair]
    angle = math.atan2(b[1] - a[1], b[0] - a[0])
    if abs(math.degrees(angle)) > MAX_TILT_DEG:
        return None
    if anchor == "face":
        return ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2), math.dist(a, b), angle
    index = 0 if side == "right" else 1
    return (a, b)[index], widths[index], angle


def mark_position(eyes: Sequence[Box], mark: Mark) -> Optional[Point]:
    frame = _frame(eyes, mark.side, mark.anchor)
    if frame is None:
        return None
    (ox, oy), unit, angle = frame
    dx, dy = SIDES[mark.side] * mark.out * unit, mark.down * unit
    return ox + dx * math.cos(angle) - dy * math.sin(angle), oy + dx * math.sin(angle) + dy * math.cos(angle)


def measure_offset(eyes: Sequence[Box], mark: Mark, point: Point) -> Optional[Tuple[float, float]]:
    """직접 찍은 점의 (out, down)을 구합니다. `mark_position`의 역계산입니다."""
    frame = _frame(eyes, mark.side, mark.anchor)
    if frame is None:
        return None
    (ox, oy), unit, angle = frame
    x, y = point[0] - ox, point[1] - oy
    along = x * math.cos(angle) + y * math.sin(angle)
    return SIDES[mark.side] * along / unit, (y * math.cos(angle) - x * math.sin(angle)) / unit


def find_face(img: Image.Image) -> Tuple[Optional[Box], List[Box], str]:
    """(얼굴, 눈 목록, 쓸 수 없는 이유)를 돌려줍니다."""
    from imgutils.detect import detect_eyes, detect_faces

    faces = detect_faces(img)
    if len(faces) != 1:
        return None, [], f"얼굴 {len(faces)}개"
    face = faces[0][0]
    if face[2] - face[0] < MIN_FACE_WIDTH:
        return None, [], "얼굴이 작음"
    eyes = [
        e[0] for e in detect_eyes(img)
        if face[0] <= (e[0][0] + e[0][2]) / 2 <= face[2] and face[1] <= (e[0][1] + e[0][3]) / 2 <= face[3]
    ]
    return face, eyes, ""


def _mean(img: Image.Image, x: float, y: float, r: int) -> Tuple[float, ...]:
    box = (int(x) - r, int(y) - r, int(x) + r + 1, int(y) + r + 1)
    return tuple(img.crop(box).resize((1, 1), Image.BOX).getpixel((0, 0)))


def _on_skin(img: Image.Image, spot: Point, face: Box, r: int) -> bool:
    """점 자리가 머리카락 등에 덮이지 않았는지, 얼굴 아래쪽 색과 비교해 확인합니다."""
    here = _mean(img, *spot, r)
    w, h = face[2] - face[0], face[3] - face[1]
    refs = [_mean(img, face[0] + w * fx, face[1] + h * 0.72, r) for fx in (0.35, 0.5, 0.65)]
    ref = min(refs, key=lambda c: math.dist(here, c))
    cooler = (ref[0] - ref[2]) - (here[0] - here[2])
    return math.dist(here, ref) <= SKIN_TOLERANCE and cooler <= HUE_TOLERANCE


def draw_mark(img: Image.Image, spot: Point, radius: float, color: Tuple[int, int, int]) -> Image.Image:
    pad = int(radius) + 4
    x0, y0 = int(spot[0]) - pad, int(spot[1]) - pad
    size = pad * 2 + 1
    mask = Image.new("L", (size * _SS, size * _SS), 0)
    cx, cy, r = (spot[0] - x0) * _SS, (spot[1] - y0) * _SS, radius * _SS
    ImageDraw.Draw(mask).ellipse((cx - r, cy - r, cx + r, cy + r), fill=int(255 * MOLE_ALPHA))
    out = img.copy()
    out.paste(color, (x0, y0), mask.resize((size, size), Image.LANCZOS))
    return out


def add_marks(img: Image.Image, marks: Sequence[Mark]) -> Tuple[Image.Image, List[str], List[str]]:
    """(그림, 찍은 점 이름, 건너뛴 이유)를 돌려줍니다. 보이는 점만 찍습니다."""
    face, eyes, reason = find_face(img)
    if face is None:
        return img, [], [reason]
    done: List[str] = []
    skipped: List[str] = []
    out = img
    for mark in marks:
        spot = mark_position(eyes, mark)
        if spot is None:
            return img, [], ["두 눈이 또렷하지 않음"]
        radius = max(MIN_RADIUS, (face[2] - face[0]) * RADIUS_PER_FACE * mark.size)
        if _on_skin(img, spot, face, max(2, round(radius))):
            out = draw_mark(out, spot, radius, mark.color)
            done.append(mark.name)
        else:
            skipped.append(f"{mark.name} 가려짐")
    return out, done, skipped


def apply_face_mole(item: Any, char: Any, quiet: bool = True) -> bool:
    """캐릭터에 `face_mole`이 있는 1인 그림이면 파일에 점을 찍습니다. 실패해도 원래 그림은 그대로 둡니다."""
    raw = getattr(char, "face_mole", None)
    if not raw or item.expected_girls != 1 or item.pose.is_two_person:
        return False
    path = Path(item.out_path)
    tmp = path.with_name(f"{path.stem}.mole.tmp")
    done: List[str] = []
    try:
        marks = parse_marks(raw)
        with Image.open(path) as src:
            fmt = src.format or "WEBP"
            img = src.convert("RGB")
        out, done, skipped = add_marks(img, marks)
        if done:
            from plepa_engine.config import WEBP_METHOD, WEBP_QUALITY

            out.save(tmp, fmt, **({"quality": WEBP_QUALITY, "method": WEBP_METHOD} if fmt == "WEBP" else {}))
            os.replace(tmp, path)
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        done, skipped = [], [f"오류: {exc}"]
    if not quiet:
        print("".join([f" [점 추가: {', '.join(done)}]"] * bool(done) + [f" [점 생략: {', '.join(skipped)}]"] * bool(skipped)), end="")
    return bool(done)
