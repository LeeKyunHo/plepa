"""
scripts/render_controlnet_guides.py
겹침·가구 구도용 OpenPose(controlnet_aux 표준 규격)·Depth(명암 층) 가이드 렌더러.

다른 스크립트에서 `face`, `draw_openpose`, `body`, `finish`를 재사용하거나
CLI(`python scripts/render_controlnet_guides.py <출력폴더>`)로 예시 3종 가이드를 생성합니다.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from PIL import Image, ImageDraw, ImageFilter

LIMBS: Tuple[Tuple[int, int], ...] = (
    (2, 3), (2, 6), (3, 4), (4, 5), (6, 7), (7, 8),
    (2, 9), (9, 10), (10, 11), (2, 12), (12, 13), (13, 14),
    (2, 1), (1, 15), (15, 17), (1, 16), (16, 18),
)
COLORS: Tuple[Tuple[int, int, int], ...] = (
    (255, 0, 0), (255, 85, 0), (255, 170, 0), (255, 255, 0), (170, 255, 0), (85, 255, 0),
    (0, 255, 0), (0, 255, 85), (0, 255, 170), (0, 255, 255), (0, 170, 255), (0, 85, 255),
    (0, 0, 255), (85, 0, 255), (170, 0, 255), (255, 0, 255), (255, 0, 170), (255, 0, 85),
)
NAMES: Tuple[str, ...] = (
    "nose", "neck", "rsho", "relb", "rwri", "lsho", "lelb", "lwri",
    "rhip", "rknee", "rank", "lhip", "lknee", "lank", "reye", "leye", "rear", "lear",
)


def face(p: Dict[str, Tuple[float, float]], scale: float) -> Dict[str, Tuple[float, float]]:
    """nose·neck 좌표에서 눈·귀 좌표를 보간 생성합니다 (정면 기준, 머리 기울기 반영)."""
    (nx, ny), (kx, ky) = p["nose"], p["neck"]
    dx, dy = nx - kx, ny - ky
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    e, r, up = 0.22 * scale, 0.45 * scale, 0.12 * scale
    p.setdefault("reye", (nx - px * e + ux * up, ny - py * e + uy * up))
    p.setdefault("leye", (nx + px * e + ux * up, ny + py * e + uy * up))
    p.setdefault("rear", (nx - px * r, ny - py * r))
    p.setdefault("lear", (nx + px * r, ny + py * r))
    return p


def draw_openpose(people: Sequence[Dict[str, Tuple[float, float]]], w: int, h: int, out: Path) -> None:
    """COCO-18 관절 목록을 controlnet_aux 표준 굵기·타원 뼈대로 렌더링해 저장합니다."""
    k = min(w, h) / 512.0
    stick, rad = 4.0 * k, 4.0 * k
    img = Image.new("RGB", (w, h), "black")
    draw = ImageDraw.Draw(img)
    angles = [math.radians(a) for a in range(0, 360, 10)]
    for person in people:
        kp = [person.get(name) for name in NAMES]
        for idx, (a, b) in enumerate(LIMBS):
            p1, p2 = kp[a - 1], kp[b - 1]
            if p1 is None or p2 is None:
                continue
            (x1, y1), (x2, y2) = p1, p2
            length = math.hypot(x2 - x1, y2 - y1)
            ang = math.atan2(y2 - y1, x2 - x1)
            mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
            pts = [
                (
                    mx + (length / 2.0) * math.cos(t) * math.cos(ang) - stick * math.sin(t) * math.sin(ang),
                    my + (length / 2.0) * math.cos(t) * math.sin(ang) + stick * math.sin(t) * math.cos(ang),
                )
                for t in angles
            ]
            draw.polygon(pts, fill=tuple(int(c * 0.6) for c in COLORS[idx]))
        for idx, pt in enumerate(kp):
            if pt is not None:
                x, y = pt
                draw.ellipse([x - rad, y - rad, x + rad, y + rad], fill=COLORS[idx])
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.save(out)


def body(
    draw: ImageDraw.ImageDraw,
    p: Dict[str, Tuple[float, float]],
    val: int,
    unit: float,
    parts: Optional[Iterable[str]] = None,
) -> None:
    """Depth 맵용 인물 실루엣(명암 층 val)을 그립니다. parts 지정 시 일부 부위만 렌더합니다."""
    def _cap(a: str, b: str, r: float) -> None:
        if p.get(a) is None or p.get(b) is None:
            return
        (x1, y1), (x2, y2) = p[a], p[b]
        draw.line([(x1, y1), (x2, y2)], fill=val, width=max(1, int(r * 2)))
        for x, y in ((x1, y1), (x2, y2)):
            draw.ellipse([x - r, y - r, x + r, y + r], fill=val)

    segs = {
        "head": None,
        "torso": None,
        "rarm": [("rsho", "relb", 0.24), ("relb", "rwri", 0.2)],
        "larm": [("lsho", "lelb", 0.24), ("lelb", "lwri", 0.2)],
        "rleg": [("rhip", "rknee", 0.32), ("rknee", "rank", 0.25)],
        "lleg": [("lhip", "lknee", 0.32), ("lknee", "lank", 0.25)],
    }
    for part in (parts or segs.keys()):
        if part == "head" and p.get("nose") is not None:
            nx, ny = p["nose"]
            draw.ellipse([nx - unit * 0.6, ny - unit * 0.75, nx + unit * 0.6, ny + unit * 0.6], fill=val)
            _cap("neck", "nose", unit * 0.22)
        elif part == "torso":
            pts = [p[n] for n in ("rsho", "lsho", "lhip", "rhip") if p.get(n) is not None]
            if len(pts) == 4:
                draw.polygon(pts, fill=val)
            _cap("rsho", "lsho", unit * 0.25)
            _cap("rhip", "lhip", unit * 0.3)
        elif part in segs and segs[part]:
            for a, b, ratio in segs[part]:
                _cap(a, b, unit * ratio)


def finish(img: Image.Image, out: Path) -> None:
    """Depth 맵에 반경 3 가우시안 블러를 적용해 RGB PNG로 저장합니다."""
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    img.filter(ImageFilter.GaussianBlur(3)).convert("RGB").save(out)


def _render_couch_demo(out_dir: Path) -> None:
    w, h, u = 1216, 832, 95
    def _sitter(cx: float, lean: float = 0.0, head_dx: float = 0.0) -> Dict[str, Tuple[float, float]]:
        return face({
            "neck": (cx + lean, 300), "nose": (cx + lean + head_dx, 220),
            "rsho": (cx - 88 + lean, 318), "lsho": (cx + 88 + lean, 318),
            "relb": (cx - 105, 440), "rwri": (cx - 45, 520), "lelb": (cx + 105, 440), "lwri": (cx + 45, 520),
            "rhip": (cx - 55, 530), "lhip": (cx + 55, 530), "rknee": (cx - 70, 600), "lknee": (cx + 70, 600),
            "rank": (cx - 65, 780), "lank": (cx + 65, 780),
        }, u)
    left_p, mid_p, right_p = _sitter(400, 25, 30), _sitter(608), _sitter(816, -25, -30)
    draw_openpose([left_p, mid_p, right_p], w, h, out_dir / "B_pose.png")
    img = Image.new("L", (w, h), 0)
    d = ImageDraw.Draw(img)
    d.rectangle([150, 250, 1066, 560], fill=60)
    d.rectangle([120, 330, 200, 640], fill=75)
    d.rectangle([1016, 330, 1096, 640], fill=75)
    d.rectangle([150, 520, 1066, 650], fill=90)
    for person, val in ((left_p, 175), (right_p, 175), (mid_p, 205)):
        body(d, person, val, u)
    for person in (left_p, mid_p, right_p):
        body(d, person, 240, u, parts=["rleg", "lleg"])
    finish(img, out_dir / "B_depth.png")


def render_demo_guides(out_dir: Path) -> None:
    """문서 동봉 예시 3종(A: 뒤에서 끌어안기, B: 3인 소파, C: 2인 침대) 가이드를 출력합니다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    # A: 2인 뒤에서 끌어안기 (832x1216)
    f_p = face({"nose": (370, 450), "neck": (372, 560), "rsho": (270, 580), "lsho": (470, 580), "relb": (255, 760), "rwri": (330, 700), "lelb": (490, 760), "lwri": (415, 705), "rhip": (320, 900), "lhip": (440, 900), "rknee": (320, 1120), "lknee": (445, 1120)}, 125)
    b_p = face({"nose": (500, 330), "neck": (505, 440), "rsho": (410, 455), "lsho": (600, 455), "relb": (275, 560), "rwri": (395, 660), "lelb": (600, 640), "lwri": (450, 690), "rhip": (480, 860), "lhip": (590, 860), "rknee": (490, 1100), "lknee": (600, 1100)}, 125)
    draw_openpose([b_p, f_p], 832, 1216, out_dir / "A_pose.png")
    img_a = Image.new("L", (832, 1216), 0)
    da = ImageDraw.Draw(img_a)
    body(da, b_p, 140, 125); body(da, f_p, 225, 125); body(da, b_p, 250, 125, parts=["rarm", "larm"])
    finish(img_a, out_dir / "A_depth.png")
    _render_couch_demo(out_dir)

    # C: 2인 침대 나란히 누움 (1216x832)
    def _lier(cy: float, arm_over: bool = False) -> Dict[str, Tuple[float, float]]:
        p = face({"nose": (215, cy), "neck": (305, cy), "rsho": (320, cy + 85), "lsho": (320, cy - 85), "relb": (470, cy + 110), "rwri": (600, cy + 100), "lelb": (470, cy - 110), "lwri": (600, cy - 100), "rhip": (640, cy + 50), "lhip": (640, cy - 50), "rknee": (840, cy + 55), "lknee": (840, cy - 55), "rank": (1030, cy + 50), "lank": (1030, cy - 50)}, 105)
        if arm_over:
            p["lelb"], p["lwri"] = (450, cy - 150), (560, cy - 225)
        p.update({"reye": (232, cy + 22), "leye": (232, cy - 22), "rear": (250, cy + 48), "lear": (250, cy - 48)})
        return p
    u_p, d_p = _lier(285), _lier(545, arm_over=True)
    draw_openpose([u_p, d_p], 1216, 832, out_dir / "C_pose.png")
    img_c = Image.new("L", (1216, 832), 0)
    dc = ImageDraw.Draw(img_c)
    dc.rectangle([60, 90, 1180, 800], fill=70); dc.rectangle([90, 150, 300, 700], fill=95)
    body(dc, u_p, 150, 105); body(dc, d_p, 200, 105); body(dc, d_p, 245, 105, parts=["larm"])
    finish(img_c, out_dir / "C_depth.png")


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = list(argv if argv is not None else sys.argv[1:])
    target = Path(args[0]) if args else Path("temp/controlnet_guides")
    render_demo_guides(target)
    print(f"ControlNet 예시 가이드 6종 생성 완료: {target}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
