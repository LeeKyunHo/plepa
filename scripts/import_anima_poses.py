"""
scripts/import_anima_poses.py
다인 포즈 라이브러리(poses.json + poses/<id>/)를 애니마용 data/anima_poses로 가져옵니다.

사람별 영역 그림은 생성에 바로 쓸 수 있게 넓히고 흐려서 저장합니다. 이미 받은 포즈의 코드(P01 등)는 바뀌지 않습니다.
사용: python scripts/import_anima_poses.py --source <pose_library 폴더>
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict

from PIL import Image, ImageFilter

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from plepa_engine.anima_pairs import LIBRARY_FILE_NAME, PAIR_POSE_DIR  # noqa: E402

# 원본 라이브러리의 시험 인물 → 자리에 맞는 몸
_BODY_BY_SOURCE = {"mob": "male", "mna": "female", "aya": "female", "rei": "female", "sra": "otokonoko", "yuu": "otokonoko"}
# 전체 동작을 사람마다 되풀이하면 사람이나 소품이 늘거나 역할이 뒤바뀌는 포즈는 영역 문구를 따로 둡니다.
_REGION_ACTIONS = {
    "trio_shoulders_2": "standing side by side, arm around another's shoulder, cowboy shot",
    "trio_shoulders_slim": "standing side by side, arm around another's shoulder, cowboy shot",
    "read_together": "sitting side by side on a sofa, looking down, upper body",
    "kneel": "holding hands, full body, from side",
}
# 애니마로 만들 수 없다고 확인한 포즈. 이유는 docs/애니마/애니마_다인포즈_제작가이드.md에 있습니다.
_EXCLUDED = {"feed"}
MASK_DILATE_PX = 25
MASK_BLUR_SIGMA = 12


def _save_mask(src: Path, dst: Path) -> None:
    mask = Image.open(src).convert("L").point(lambda v: 255 if v else 0)
    mask.filter(ImageFilter.MaxFilter(MASK_DILATE_PX)).filter(ImageFilter.GaussianBlur(MASK_BLUR_SIGMA)).save(dst, optimize=True)


def import_library(source: Path, dest: Path = PAIR_POSE_DIR) -> Dict[str, Any]:
    poses = json.loads((source / "poses.json").read_text(encoding="utf-8"))["poses"]
    lib_path = dest / LIBRARY_FILE_NAME
    previous = json.loads(lib_path.read_text(encoding="utf-8"))["poses"] if lib_path.is_file() else {}
    code_by_id = {item["id"]: code for code, item in previous.items()}
    next_no = max((int(c[1:]) for c in previous), default=0) + 1
    out: Dict[str, Any] = dict(previous)
    dest.mkdir(parents=True, exist_ok=True)
    for pose in poses:
        if pose["id"] in _EXCLUDED:
            continue
        code = code_by_id.get(pose["id"])
        if code is None:
            code, next_no = f"P{next_no:02d}", next_no + 1
        depth_name = f"anima_{code}_depth.png"
        Image.open(source / pose["depth"]).convert("L").save(dest / depth_name, optimize=True)
        slots = []
        for slot in pose["slots"]:
            mask_name = f"anima_{code}_mask_{slot['slot']}.png"
            _save_mask(source / slot["mask"], dest / mask_name)
            slots.append({
                "role": slot["role"], "body": _BODY_BY_SOURCE[slot["original_character"]],
                "action": slot["slot_action"], "mask": mask_name,
            })
        old = previous.get(code, {})
        out[code] = {
            "id": pose["id"], "label": pose["name_ko"], "size": pose["size"], "prompt": pose["action"],
            "region_prompt": _REGION_ACTIONS.get(pose["id"], ""), "background": pose["background"],
            "depth": depth_name, "slots": slots,
            "status": old.get("status", "untested"), "note": old.get("note", pose["note"]),
        }
        out[code].update({key: old[key] for key in ("short_bottom", "close") if key in old})
    data = {
        "schema": 1,
        "status_rule": "애니마 실제 생성 결과를 눈으로 본 기록. ok 바로 사용, check 결과 확인 필요, untested 확인 전",
        "poses": dict(sorted(out.items())),
    }
    lib_path.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description="다인 포즈 라이브러리를 data/anima_poses로 가져옵니다.")
    parser.add_argument("--source", type=Path, required=True, help="poses.json이 있는 pose_library 폴더")
    args = parser.parse_args()
    data = import_library(args.source)
    print(f"포즈 {len(data['poses'])}개를 {PAIR_POSE_DIR}에 저장했습니다.")


if __name__ == "__main__":
    main()
