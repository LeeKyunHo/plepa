"""
scripts/pose_guide.py
다인 포즈의 깊이 그림과 사람별 영역 그림을 만듭니다. 쓰는 순서는 docs/애니마/어려운_포즈_제작법.md에 있습니다.

  python scripts/pose_guide.py sketch <설계.json> <출력폴더>            관절 좌표로 뼈대 가이드를 그립니다
  python scripts/pose_guide.py image <그림> <점.json> <출력폴더>        잘 나온 그림 한 장을 가이드로 바꿉니다
  python scripts/pose_guide.py close P05 P06                            등록된 전신 포즈에 허벅지 위 화각을 추가합니다

설계.json: {"size":[832,1216], "background":40, "people":[{"unit":95, "joints":{"nose":[x,y,z], "neck":..., "rsho":..., ...}}]}
  사람마다 "facing"에 front, left, right를 적으면 몸의 앞쪽을 볼록하게 그립니다. 빠지면 앞뒤가 뒤집힐 수 있습니다.
  "height":0.93처럼 적으면 발끝을 고정하고 키와 덩치를 함께 바꿉니다. "touch":[[0,"lwri",1,"rwri"]]는 맞잡은 손을 다시 붙입니다.
  "view":[왼쪽, 위, 폭]은 그 자리만 화면 가득 당깁니다. 허벅지 위나 배꼽 위로 자를 때 씁니다.
  z는 0~255이며 클수록 카메라에 가깝습니다. 없는 관절은 그리지 않습니다.
점.json: [[[x,y], ...], [[x,y], ...]]  사람마다 머리, 몸통, 팔, 다리 위에 하나씩 찍은 점입니다.
image는 SAM 파일이 필요합니다(--sam 또는 환경 변수 PLEPA_SAM). 스스로 내려받지 않습니다.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Sequence, Tuple

import numpy as np
from PIL import Image, ImageFilter

DEPTH_MODEL_ID = "depth-anything/Depth-Anything-V2-Small-hf"
MASK_DILATE_PX = 25
MASK_BLUR_SIGMA = 12
SLOT_NAMES = "ABC"
LARGE_PIECE = 0.12  # 옷 한 벌이나 다리 한쪽보다 큰 조각
# (시작 관절, 끝 관절, 시작 굵기, 끝 굵기). 굵기는 unit(머리 반지름의 약 1.5배)에 대한 비율
_LIMBS: Tuple[Tuple[str, str, float, float], ...] = (
    ("neck", "nose", 0.26, 0.26),
    ("rsho", "relb", 0.27, 0.22), ("relb", "rwri", 0.21, 0.15),
    ("lsho", "lelb", 0.27, 0.22), ("lelb", "lwri", 0.21, 0.15),
    ("rhip", "rknee", 0.42, 0.30), ("rknee", "rank", 0.28, 0.18),
    ("lhip", "lknee", 0.42, 0.30), ("lknee", "lank", 0.28, 0.18),
    ("rsho", "lsho", 0.30, 0.30), ("rhip", "lhip", 0.42, 0.42),
)
_HANDS = ("rwri", "lwri")


def _capsule(z: np.ndarray, owner: np.ndarray, a: Sequence[float], b: Sequence[float], r1: float, r2: float, who: int) -> None:
    """두 점을 잇는 둥근 막대를 더 가까운 쪽이 보이게 그립니다."""
    yy, xx = np.mgrid[0:z.shape[0], 0:z.shape[1]].astype(np.float32)
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = np.clip(((xx - a[0]) * dx + (yy - a[1]) * dy) / length2, 0, 1) if length2 > 1e-4 else np.zeros_like(xx)
    radius = r1 + t * (r2 - r1)
    d2 = (xx - a[0] - t * dx) ** 2 + (yy - a[1] - t * dy) ** 2
    height = a[2] + t * (b[2] - a[2]) + np.sqrt(np.clip(1 - d2 / radius ** 2, 0, 1)) * 12
    hit = (d2 <= radius ** 2) & (height > z)
    z[hit], owner[hit] = height[hit], who


def _front_relief(z: np.ndarray, owner: np.ndarray, joints: Dict[str, Any], unit: float, who: int) -> None:
    """코와 가슴을 볼록하게 해 앞면임을 알립니다. 이것이 없으면 뒷모습으로 읽힐 수 있습니다."""
    x, y, near = joints["nose"]
    _capsule(z, owner, (x, y - unit * 0.08, near + 10), (x, y + unit * 0.08, near + 16), unit * 0.10, unit * 0.13, who)
    for side in ("rsho", "lsho"):
        sx, sy, sz = joints[side]
        cx = sx + (joints["neck"][0] - sx) * 0.42
        _capsule(z, owner, (cx, sy + unit * 0.75, sz + 14), (cx, sy + unit * 0.85, sz + 16), unit * 0.36, unit * 0.36, who)


def _side_relief(z: np.ndarray, owner: np.ndarray, joints: Dict[str, Any], unit: float, who: int, side: int) -> None:
    """옆모습에서 가슴이 나온 쪽을 그려 몸의 앞뒤를 알립니다. 이것이 없으면 뒤에서 안는 자세가 마주 안기가 됩니다."""
    x, y, near = joints["neck"]
    _capsule(z, owner, (x + side * unit * 0.42, y + unit * 0.95, near + 8), (x + side * unit * 0.48, y + unit * 1.15, near + 8), unit * 0.36, unit * 0.40, who)


def apply_heights(spec: Dict[str, Any]) -> Dict[str, Any]:
    """사람마다 적은 height 비율로 발끝을 고정한 채 키우거나 줄이고, touch로 묶은 관절을 다시 맞붙입니다."""
    people = []
    for person in spec["people"]:
        ratio, joints = float(person.get("height", 1.0)), person["joints"]
        ground = max(j[1] for j in joints.values())
        middle = sum(j[0] for j in joints.values()) / len(joints)
        moved = {k: [middle + (x - middle) * ratio, ground + (y - ground) * ratio, z] for k, (x, y, z) in joints.items()}
        people.append({**person, "unit": person["unit"] * ratio, "joints": moved})
    for first, joint_a, second, joint_b in spec.get("touch", []):
        a, b = people[first]["joints"], people[second]["joints"]
        a[joint_a] = b[joint_b] = [(p + q) / 2 for p, q in zip(a[joint_a], b[joint_b])]
    return {**spec, "people": people}


def apply_view(spec: Dict[str, Any]) -> Dict[str, Any]:
    """view로 적은 자리만 화면 가득 보이게 당깁니다. 얼굴이 커지고 발은 화면 밖으로 나갑니다."""
    if "view" not in spec:
        return spec
    left, top, width = spec["view"]
    zoom = spec["size"][0] / width
    people = [
        {**p, "unit": p["unit"] * zoom, "joints": {k: [(x - left) * zoom, (y - top) * zoom, z] for k, (x, y, z) in p["joints"].items()}}
        for p in spec["people"]
    ]
    return {**spec, "people": people}


def render_sketch(spec: Dict[str, Any]) -> Tuple[Image.Image, List[Image.Image]]:
    """관절 설계에서 깊이 그림과 사람별 영역(흑백)을 만듭니다."""
    spec = apply_view(apply_heights(spec))
    width, height = spec["size"]
    z = np.linspace(spec.get("background", 40), spec.get("background", 40) + 25, height, dtype=np.float32)[:, None].repeat(width, 1)
    owner = np.full((height, width), -1)
    for who, person in enumerate(spec["people"]):
        joints, unit = person["joints"], float(person["unit"])
        for a, b, r1, r2 in _LIMBS:
            if a in joints and b in joints:
                _capsule(z, owner, joints[a], joints[b], unit * r1, unit * r2, who)
        if all(k in joints for k in ("rsho", "lsho", "rhip", "lhip")):
            for sho, hip in (("rsho", "rhip"), ("lsho", "lhip"), ("neck", "hip")):
                hips = [(p + q) / 2 for p, q in zip(joints["rhip"], joints["lhip"])]
                _capsule(z, owner, joints[sho], hips if hip == "hip" else joints[hip], unit * 0.42, unit * 0.46, who)
        if "nose" in joints:
            x, y, near = joints["nose"]
            _capsule(z, owner, (x, y - unit * 0.18, near), (x, y + unit * 0.12, near), unit * 0.62, unit * 0.52, who)
        if person.get("facing") in ("left", "right") and {"rsho", "lsho", "neck"} <= joints.keys():
            _side_relief(z, owner, joints, unit, who, -1 if person["facing"] == "left" else 1)
        if person.get("facing") == "front" and "nose" in joints and {"rsho", "lsho"} <= joints.keys():
            _front_relief(z, owner, joints, unit, who)
        for hand in _HANDS:
            if hand in joints:
                _capsule(z, owner, joints[hand], joints[hand], unit * 0.24, unit * 0.24, who)
    depth = Image.fromarray(z.clip(0, 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(3))
    return depth, [Image.fromarray(((owner == i) * 255).astype(np.uint8)) for i in range(len(spec["people"]))]


def _depth_of(image: Image.Image) -> Image.Image:
    import torch
    from transformers import AutoImageProcessor, AutoModelForDepthEstimation

    processor = AutoImageProcessor.from_pretrained(DEPTH_MODEL_ID, local_files_only=True)
    model = AutoModelForDepthEstimation.from_pretrained(DEPTH_MODEL_ID, local_files_only=True).eval()
    with torch.no_grad():
        raw = model(**processor(images=image, return_tensors="pt")).predicted_depth
    raw = torch.nn.functional.interpolate(raw[None], size=image.size[::-1], mode="bicubic")[0, 0].numpy()
    return Image.fromarray(((raw - raw.min()) / (np.ptp(raw) + 1e-6) * 255).clip(0, 255).astype(np.uint8))


def split_people(image: Image.Image, points: Sequence[Sequence[Sequence[int]]], sam_path: Path) -> List[Image.Image]:
    """점마다 조각을 따로 잘라 사람별로 합칩니다. 겹친 자리는 더 작은 조각의 주인에게 줍니다."""
    from ultralytics import SAM

    sam, array = SAM(str(sam_path)), np.asarray(image)[:, :, ::-1].copy()
    size = np.full(array.shape[:2], 1e9)
    owner = np.full(array.shape[:2], -1)
    for who, person in enumerate(points):
        for point in person:
            found = sam.predict(array, points=[[list(point)]], labels=[[1]], device="cpu", verbose=False)[0].masks
            if found is None or not len(found.data):
                continue
            piece = Image.fromarray((found.data[0].cpu().numpy() > 0).astype(np.uint8) * 255).resize(image.size, Image.Resampling.NEAREST)
            hit = np.asarray(piece) > 0
            area = float(hit.mean())
            print(f"  {SLOT_NAMES[who]} {tuple(point)}: 화면의 {area:.1%}" + (" ← 배경을 찍었는지 확인" if area > LARGE_PIECE else ""))
            take = hit & (area < size)
            if area < 0.5:  # 화면 절반을 넘는 조각은 배경을 잡은 것
                size[take], owner[take] = area, who
    return [Image.fromarray(((owner == i) * 255).astype(np.uint8)) for i in range(len(points))]


def save_guide(depth: Image.Image, masks: Sequence[Image.Image], out_dir: Path, source: Image.Image) -> None:
    """생성에 쓸 depth.png, mask_A.png…와 눈으로 확인할 check.png를 저장합니다."""
    out_dir.mkdir(parents=True, exist_ok=True)
    depth.convert("L").save(out_dir / "depth.png", optimize=True)
    for name, mask in zip(SLOT_NAMES, masks):
        soft = mask.convert("L").filter(ImageFilter.MaxFilter(MASK_DILATE_PX)).filter(ImageFilter.GaussianBlur(MASK_BLUR_SIGMA))
        soft.save(out_dir / f"mask_{name}.png", optimize=True)
    tint = np.asarray(source.convert("RGB")).astype(np.float32) * 0.45
    for color, mask in zip(((255, 80, 80), (80, 140, 255), (90, 220, 90)), masks):
        tint[np.asarray(mask) > 0] += np.array(color) * 0.55
    sheet = Image.new("RGB", (source.width * 3, source.height))
    for i, part in enumerate((source, depth, Image.fromarray(tint.clip(0, 255).astype(np.uint8)))):
        sheet.paste(part.convert("RGB"), (source.width * i, 0))
    sheet.resize((sheet.width // 2, sheet.height // 2)).save(out_dir / "check.png")


def make_close_guides(library: Path, codes: Sequence[str], height: int, size: Tuple[int, int]) -> None:
    """등록된 다인 포즈의 가이드 윗부분만 잘라 키워, 얼굴이 크게 나오는 화각을 추가합니다. 원래 가이드는 남깁니다."""
    path = library / "poses.json"
    data = json.loads(path.read_text(encoding="utf-8"))

    def cut(name: str) -> str:
        new_name = name.replace("anima_", "anima_close_", 1)
        with Image.open(library / name) as raw:
            part = raw.convert("L").crop((0, 0, raw.width, height))
        part.resize(size, Image.Resampling.LANCZOS).save(library / new_name, optimize=True)
        return new_name

    for code in codes:
        item = data["poses"][code]
        ratio = (item["size"][0] / height) / (size[0] / size[1])
        if not 0.97 < ratio < 1.03:
            raise ValueError(f"{code}: 자른 자리와 그림의 비율이 달라 인물이 찌그러집니다(차이 {ratio:.2f}배)")
        item["close"] = {"size": list(size), "depth": cut(item["depth"]), "masks": [cut(s["mask"]) for s in item["slots"]]}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")


def main() -> int:
    parser = argparse.ArgumentParser(description="다인 포즈의 깊이 그림과 사람별 영역 그림을 만듭니다.")
    commands = parser.add_subparsers(dest="command", required=True)
    sketch = commands.add_parser("sketch", help="관절 설계로 뼈대 가이드를 그립니다")
    sketch.add_argument("spec", type=Path)
    sketch.add_argument("out", type=Path)
    image = commands.add_parser("image", help="그림 한 장을 가이드로 바꿉니다")
    image.add_argument("picture", type=Path)
    image.add_argument("points", type=Path)
    image.add_argument("out", type=Path)
    image.add_argument("--sam", type=Path, default=Path(os.environ.get("PLEPA_SAM", "")))
    close = commands.add_parser("close", help="등록된 포즈를 허벅지 위로 당긴 화각을 추가합니다")
    close.add_argument("codes", nargs="+")
    close.add_argument("--height", type=int, default=832, help="위에서부터 남길 높이(픽셀)")
    close.add_argument("--size", type=int, nargs=2, default=(1024, 1024))
    close.add_argument("--library", type=Path, default=Path(__file__).resolve().parent.parent / "data" / "anima_poses")
    args = parser.parse_args()
    if args.command == "close":
        make_close_guides(args.library, args.codes, args.height, tuple(args.size))
        print(f"당긴 화각 추가: {', '.join(args.codes)}")
        return 0
    if args.command == "sketch":
        depth, masks = render_sketch(json.loads(args.spec.read_text(encoding="utf-8")))
        save_guide(depth, masks, args.out, depth)
    else:
        if not args.sam.is_file():
            parser.error("SAM 파일이 없습니다. --sam 또는 PLEPA_SAM으로 sam2.1_b.pt 위치를 알려 주세요.")
        with Image.open(args.picture) as raw:
            source = raw.convert("RGB")
        masks = split_people(source, json.loads(args.points.read_text(encoding="utf-8")), args.sam)
        save_guide(_depth_of(source), masks, args.out, source)
    print(f"저장: {args.out} (check.png에서 사람별 색이 맞는지 먼저 보세요)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
