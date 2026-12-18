"""
projects/dungeon_tavern/generate_v2_assets.py
v2.0 신규 에셋 32장(배경 6 · 요리 8 · 몬스터 12 · 여성 NPC 6) SDXL 일괄 생성기.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from plepa_engine.comfy_client import ComfyClient  # noqa: E402
from plepa_engine.workflow_templates import build_sdxl_workflow  # noqa: E402

HERE = Path(__file__).resolve().parent
DEFAULT_MANIFEST = HERE / "v2_assets_manifest.json"
ASSETS_ROOT = HERE / "assets"
OUT_ROOT = ASSETS_ROOT / "v2_extra"


def load_manifest(manifest_path: Path = DEFAULT_MANIFEST) -> Dict[str, Any]:
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def resolve_out_path(item: Dict[str, Any]) -> Path:
    base = ASSETS_ROOT if item.get("out_root") == "assets" else OUT_ROOT
    return base / item["subdir"] / item["filename"]


def generate_one(
    client: ComfyClient,
    item: Dict[str, Any],
    style_prefix: str,
    base_negative: str,
    path_by_id: Dict[str, Path],
    overwrite: bool = False,
) -> Path:
    out_path = resolve_out_path(item)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists() and not overwrite:
        print(f"  [SKIP] {item['id']} -> {out_path.name} (already exists)")
        return out_path

    item_prefix = item.get("style_prefix", style_prefix)
    pos = f"{item_prefix}, {item['positive']}".strip(", ") if item_prefix else item["positive"].strip(", ")
    extra_neg = item.get("negative", "").strip()
    neg = f"{base_negative}, {extra_neg}".strip(", ") if extra_neg else base_negative

    ref_name = None
    ref_file = None
    if item.get("ref_path"):
        ref_file = HERE / item["ref_path"]
    elif item.get("ref_from"):
        ref_file = path_by_id.get(item["ref_from"])
        if not ref_file:
            ref_file = OUT_ROOT / "mon" / f"{item['ref_from']}.webp"
    if ref_file is not None:
        if not ref_file.is_file():
            raise FileNotFoundError(f"Missing reference asset '{ref_file}' for '{item['id']}'")
        ref_name = client.upload_image(ref_file)

    use_fd = bool(item.get("face_detailer", False))
    ref_mode = item.get("ref_mode") or ("face_only" if ref_name else "full")
    ref_weight = float(item.get("ref_weight", 0.45))

    init_name = None
    if item.get("init_path"):
        init_file = HERE / item["init_path"]
        if not init_file.is_file():
            raise FileNotFoundError(f"Missing init asset '{init_file}' for '{item['id']}'")
        init_name = client.upload_image(init_file)
    denoise = float(item.get("denoise", 1.0))
    detailer_pos = item.get("detailer_positive_prompt") or (pos if use_fd else None)

    wf = build_sdxl_workflow(
        positive_prompt=pos,
        negative_prompt=neg,
        output_prefix=f"dt_v2_{item['id']}",
        seed=int(item.get("seed", -1)),
        width=int(item["width"]),
        height=int(item["height"]),
        use_face_detailer=use_fd,
        use_hand_detailer=False,
        use_upscale=False,
        ref_image_name=ref_name,
        ref_weight=ref_weight,
        ref_mode=ref_mode,
        detailer_positive_prompt=detailer_pos,
        init_image_name=init_name,
        denoise=denoise,
    )

    t0 = time.time()
    client.generate_image(wf, out_path, timeout_sec=600.0)
    elapsed = time.time() - t0
    print(f"  [OK] {item['id']} ({item['width']}x{item['height']}, fd={use_fd}, ref={ref_mode if ref_name else 'none'}) -> {out_path.relative_to(ASSETS_ROOT)} ({elapsed:.1f}s)")
    return out_path


def verify_manifest_outputs(items: List[Dict[str, Any]]) -> int:
    import re
    from PIL import Image
    missing, bad_name, bad_size = [], [], []
    for it in items:
        p = resolve_out_path(it)
        if not p.is_file():
            missing.append(it["filename"])
            continue
        if re.search(r"[^0-9A-Za-z가-힣\-_~]", p.stem):
            bad_name.append(p.name)
        with Image.open(p) as im:
            if im.size != (int(it["width"]), int(it["height"])):
                bad_size.append((p.name, im.size, (it["width"], it["height"])))
    print(f"[VERIFY] total={len(items)} missing={len(missing)} bad_name={len(bad_name)} bad_size={len(bad_size)}")
    if missing: print("  missing:", missing[:10])
    if bad_name: print("  bad_name:", bad_name)
    if bad_size: print("  bad_size:", bad_size[:10])
    return 0 if not (missing or bad_name or bad_size) else 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate dungeon_tavern v2.x extra assets")
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--group", choices=["P0", "P1", "P2", "P3", "all"], default="all")
    parser.add_argument("--ids", nargs="*", default=None, help="Optional subset of item IDs")
    parser.add_argument("--overwrite", action="store_true")
    parser.add_argument("--verify", action="store_true", help="Only verify output files exist, names, and sizes")
    args = parser.parse_args()

    manifest = load_manifest(args.manifest)
    items: List[Dict[str, Any]] = manifest["items"]
    path_by_id: Dict[str, Path] = {it["id"]: resolve_out_path(it) for it in items}

    selected = items
    if args.group != "all":
        selected = [it for it in selected if it.get("group") == args.group]
    if args.ids:
        want = set(args.ids)
        selected = [it for it in selected if it["id"] in want]

    if args.verify:
        return verify_manifest_outputs(selected)

    if not selected:
        print("No matching items to generate.")
        return 1

    print(f"=== dungeon_tavern v2_extra generator: {len(selected)} items (group={args.group}, overwrite={args.overwrite}) ===")
    client = ComfyClient()
    with client.session():
        for it in selected:
            generate_one(
                client=client,
                item=it,
                style_prefix=manifest["style_prefix"],
                base_negative=manifest["base_negative"],
                path_by_id=path_by_id,
                overwrite=args.overwrite,
            )
    print(f"=== DONE: {len(selected)} items processed ===")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
