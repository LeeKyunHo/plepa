"""완성된 그림에서 눈을 찾아 정해진 자리에 눈물점을 하나 찍습니다.

LoRA나 문구만으로는 점이 반대쪽 눈으로 가거나 두 개로 늘어나서, 캐릭터 JSON의 `face_mole`이 있으면 생성 뒤에 찍습니다.
기준 자리는 직접 찍은 16장에서 잰 값의 중앙값입니다. 눈 두 개가 또렷이 보이지 않으면 찍지 않습니다.
"""

from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw

Box = Tuple[float, float, float, float]

SIDES = ("right", "left")  # 캐릭터 기준. 정면 그림에서 right는 화면 왼쪽 눈
OFFSET_OUT = 0.32  # 눈 중심에서 바깥쪽으로, 눈 폭 대비
OFFSET_DOWN = 0.37  # 눈 중심에서 아래로, 눈 폭 대비
RADIUS_PER_FACE = 2.2 / 250
MOLE_COLOR = (62, 34, 34)
MOLE_ALPHA = 0.88
MAX_TILT_DEG = 50.0
MIN_FACE_WIDTH = 70
MIN_EYE_RATIO = 0.45  # 두 눈 폭 비율. 이보다 작으면 옆얼굴로 봄
SKIN_TOLERANCE = 110.0  # 홍조가 짙은 볼까지 통과하는 값
HUE_TOLERANCE = 45.0  # 볼보다 파랗거나 보랏빛이면 머리카락으로 봄
_SS = 4


def normalize_side(value: Any) -> str:
    side = str(value or "").strip().lower()
    return side if side in SIDES else ""


def mole_position(eyes: Sequence[Box], side: str) -> Optional[Tuple[float, float]]:
    """눈 두 개의 상자에서 점 자리를 구합니다. 고개가 많이 누웠거나 옆얼굴이면 None입니다."""
    if len(eyes) != 2 or side not in SIDES:
        return None
    left, right = sorted(eyes, key=lambda b: b[0] + b[2])
    widths = [left[2] - left[0], right[2] - right[0]]
    if min(widths) <= 0 or min(widths) / max(widths) < MIN_EYE_RATIO:
        return None
    centers = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in (left, right)]
    angle = math.atan2(centers[1][1] - centers[0][1], centers[1][0] - centers[0][0])
    if abs(math.degrees(angle)) > MAX_TILT_DEG:
        return None
    index, out = (0, -1.0) if side == "right" else (1, 1.0)
    dx, dy = out * OFFSET_OUT * widths[index], OFFSET_DOWN * widths[index]
    x = centers[index][0] + dx * math.cos(angle) - dy * math.sin(angle)
    y = centers[index][1] + dx * math.sin(angle) + dy * math.cos(angle)
    return x, y


def _mean(img: Image.Image, x: float, y: float, r: int) -> Tuple[float, ...]:
    box = (int(x) - r, int(y) - r, int(x) + r + 1, int(y) + r + 1)
    return tuple(img.crop(box).resize((1, 1), Image.BOX).getpixel((0, 0)))


def _on_skin(img: Image.Image, spot: Tuple[float, float], face: Box, r: int) -> bool:
    """점 자리가 머리카락이나 손 뒤가 아니라 볼인지, 얼굴 아래쪽 색과 비교해 확인합니다."""
    here = _mean(img, *spot, r)
    w, h = face[2] - face[0], face[3] - face[1]
    refs = [_mean(img, face[0] + w * fx, face[1] + h * 0.72, r) for fx in (0.35, 0.5, 0.65)]
    ref = min(refs, key=lambda c: math.dist(here, c))
    cooler = (ref[0] - ref[2]) - (here[0] - here[2])
    return math.dist(here, ref) <= SKIN_TOLERANCE and cooler <= HUE_TOLERANCE


def draw_mole(img: Image.Image, spot: Tuple[float, float], radius: float) -> Image.Image:
    pad = int(radius) + 4
    x0, y0 = int(spot[0]) - pad, int(spot[1]) - pad
    size = pad * 2 + 1
    mask = Image.new("L", (size * _SS, size * _SS), 0)
    cx, cy, r = (spot[0] - x0) * _SS, (spot[1] - y0) * _SS, radius * _SS
    ImageDraw.Draw(mask).ellipse((cx - r, cy - r, cx + r, cy + r), fill=int(255 * MOLE_ALPHA))
    out = img.copy()
    out.paste(MOLE_COLOR, (x0, y0), mask.resize((size, size), Image.LANCZOS))
    return out


def add_mole(img: Image.Image, side: str) -> Tuple[Image.Image, str]:
    """(그림, 건너뛴 이유)를 돌려줍니다. 찍었으면 이유가 빈 글자입니다."""
    from imgutils.detect import detect_eyes, detect_faces

    faces = detect_faces(img)
    if len(faces) != 1:
        return img, f"얼굴 {len(faces)}개"
    face = faces[0][0]
    width = face[2] - face[0]
    if width < MIN_FACE_WIDTH:
        return img, "얼굴이 작음"
    eyes: List[Box] = [
        e[0] for e in detect_eyes(img)
        if face[0] <= (e[0][0] + e[0][2]) / 2 <= face[2] and face[1] <= (e[0][1] + e[0][3]) / 2 <= face[3]
    ]
    spot = mole_position(eyes, side)
    if spot is None:
        return img, "두 눈이 또렷하지 않음"
    radius = max(1.3, width * RADIUS_PER_FACE)
    if not _on_skin(img, spot, face, max(2, round(radius))):
        return img, "점 자리가 가려짐"
    return draw_mole(img, spot, radius), ""


def apply_face_mole(item: Any, char: Any, quiet: bool = True) -> bool:
    """캐릭터에 `face_mole`이 있는 1인 그림이면 파일에 점을 찍습니다. 실패해도 원래 그림은 그대로 둡니다."""
    side = normalize_side(getattr(char, "face_mole", ""))
    if not side or item.expected_girls != 1 or item.pose.is_two_person:
        return False
    path = Path(item.out_path)
    tmp = path.with_name(f"{path.stem}.mole.tmp")
    try:
        with Image.open(path) as src:
            fmt = src.format or "WEBP"
            img = src.convert("RGB")
        out, reason = add_mole(img, side)
        if not reason:
            from plepa_engine.config import WEBP_METHOD, WEBP_QUALITY

            out.save(tmp, fmt, **({"quality": WEBP_QUALITY, "method": WEBP_METHOD} if fmt == "WEBP" else {}))
            os.replace(tmp, path)
    except Exception as exc:
        tmp.unlink(missing_ok=True)
        reason = f"오류: {exc}"
    if not quiet:
        print(" [눈물점 추가]" if not reason else f" [눈물점 생략: {reason}]", end="")
    return not reason
