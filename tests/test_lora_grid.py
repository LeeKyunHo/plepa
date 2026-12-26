"""오프라인 단위 테스트: grid.py 및 eval_lora_grid.py."""
from __future__ import annotations

import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))

from eval_lora_grid import build_cell_workflow, resolve_epoch_lora_files  # noqa: E402
from lora_tools.grid import (  # noqa: E402
    build_eval_matrix,
    render_xy_sheets,
    score_eval_results,
)


def test_build_eval_matrix_count_60():
    lora_files = [(f"ep{e:02d}", f"oc-{e:06d}.safetensors") for e in (4, 6, 8, 10)]
    cells = build_eval_matrix(trigger_token="oc_v1", lora_files=lora_files, seeds=(101, 202, 303))
    # (1 base + 4 epochs) * 4 prompts * 3 seeds = 60
    assert len(cells) == 60
    assert all(c.lora_name is None and not c.prompt.startswith("oc_v1") for c in cells if c.label == "base")
    assert all(c.prompt.startswith("oc_v1, ") for c in cells if c.label != "base")


def test_render_xy_sheets_and_pagination(tmp_path: Path):
    img_path = tmp_path / "tile.png"
    Image.new("RGB", (64, 96), (120, 80, 200)).save(img_path, format="PNG")
    rows = ["base", "ep04", "ep06"]
    cols = ["front_s101", "new_outfit_s101"]
    img_map = {(r, c): img_path for r in rows for c in cols}
    sheets = render_xy_sheets(
        row_labels=rows,
        col_labels=cols,
        image_map=img_map,
        out_dir=tmp_path / "sheets",
        cell_size=(160, 232),
        max_rows_per_page=2,
    )
    assert len(sheets) == 2
    assert all(p.is_file() and p.suffix == ".webp" for p in sheets)


def test_score_eval_results_metrics():
    cells = build_eval_matrix(
        trigger_token="oc_v1",
        lora_files=[("ep04", "oc-000004.safetensors")],
        seeds=(1,),
        include_base=False,
    )
    tags = {
        c.filename: {
            "brown_hair": 0.9,
            "amber_eyes": 0.85,
            "lab_coat": 0.9 if c.prompt_key == "new_outfit" else 0.0,
            "maid": 0.8 if c.prompt_key == "new_outfit" else 0.0,
        }
        for c in cells
    }
    summary = score_eval_results(
        cells=cells,
        tag_results=tags,
        core_eval_tags=["brown_hair", "amber_eyes"],
        watched_train_outfits=["maid"],
    )
    ep = summary["ep04"]
    assert ep["core_identity_hits"] == 4
    assert ep["core_identity_rate"] == 1.0
    assert ep["new_outfit_hits"] == 1
    assert ep["outfit_bleed_hits"] == 1


def test_resolve_epoch_files_and_workflow_lora(tmp_path: Path):
    ldir = tmp_path / "loras"
    ldir.mkdir()
    (ldir / "oc_v1-000004.safetensors").write_bytes(b"a")
    (ldir / "oc_v1-000008.safetensors").write_bytes(b"b")
    (ldir / "oc_v1.safetensors").write_bytes(b"final")
    (ldir / "oc_v10-000006.safetensors").write_bytes(b"other")
    matched, missing = resolve_epoch_lora_files(ldir, [4, 6, 8, 10], output_name="oc_v1", max_epoch=10)
    assert matched == [
        ("ep04", "oc_v1-000004.safetensors"),
        ("ep08", "oc_v1-000008.safetensors"),
        ("ep10", "oc_v1.safetensors"),
    ]
    assert missing == [6]

    cell = build_eval_matrix(trigger_token="oc_v1", lora_files=matched[:1], seeds=(1,), include_base=False)[0]
    wf = build_cell_workflow(cell, ckpt="anim8Draw_v70f.fp16.safetensors")
    class_types = {node.get("class_type") for node in wf.values() if isinstance(node, dict)}
    assert "LoraLoader" in class_types
