"""오프라인 단위 테스트: dataset_checks.py 및 prepare_lora_dataset.py."""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

import pytest
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from lora_tools.dataset_checks import (  # noqa: E402
    ensure_outside_repo,
    inspect_images,
    list_dataset_images,
)
from prepare_lora_dataset import prepare_dataset  # noqa: E402


def _save_img(path: Path, size: tuple[int, int], color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path, format="PNG")


def _write_char_cfg(path: Path) -> Path:
    cfg = {
        "name": "oc_alpha",
        "trigger_token": "oc_alpha_v1",
        "identity_tags_to_strip": ["blue_hair"],
        "always_keep_tags": ["1girl", "solo"],
        "drop_quality_tags": ["best_quality"],
    }
    path.write_text(json.dumps(cfg), encoding="utf-8")
    return path


def test_ensure_outside_repo_blocks_inside_parent_and_traversal(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    with pytest.raises(ValueError):
        ensure_outside_repo(repo / "out", repo)
    with pytest.raises(ValueError):
        ensure_outside_repo(tmp_path, repo)  # ancestor (parent) of repo
    with pytest.raises(ValueError):
        ensure_outside_repo(tmp_path / ".." / "escape", repo)
    ok = ensure_outside_repo(tmp_path / "external_out", repo)
    assert ok == (tmp_path / "external_out").resolve()


def test_prepare_dataset_refuses_non_dataset_nonempty_folder(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    src = tmp_path / "src"
    _save_img(src / "01.png", (832, 1216), (20, 30, 40))
    cfg = _write_char_cfg(tmp_path / "char.json")
    existing = tmp_path / "unrelated"
    existing.mkdir()
    (existing / "keep_me.txt").write_text("important", encoding="utf-8")
    with pytest.raises(ValueError):
        prepare_dataset(
            input_dir=src,
            char_config_path=cfg,
            out_dir=existing,
            repo_root=repo,
            read_tags_fn=lambda _: {"1girl": 0.9},
            general_tags={"1girl"},
        )
    assert (existing / "keep_me.txt").is_file()


def test_inspect_images_detects_low_res_and_duplicates(tmp_path: Path):
    img_dir = tmp_path / "imgs"
    _save_img(img_dir / "a.png", (832, 1216), (10, 20, 30))
    _save_img(img_dir / "b.png", (832, 1216), (10, 20, 30))  # duplicate
    _save_img(img_dir / "c.png", (512, 640), (90, 80, 70))  # low res
    report = inspect_images(list_dataset_images(img_dir))
    assert report["count"] == 3
    assert len(report["duplicates"]) == 1
    assert any("저해상도" in w for w in report["warnings"])
    assert any("권장 장수" in w for w in report["warnings"])


def test_list_dataset_images_skips_symlink(tmp_path: Path):
    img_dir = tmp_path / "imgs"
    real = tmp_path / "real.png"
    _save_img(real, (832, 1216), (5, 5, 5))
    img_dir.mkdir()
    _save_img(img_dir / "ok.png", (832, 1216), (1, 2, 3))
    try:
        os.symlink(real, img_dir / "sym.png")
    except OSError:
        pytest.skip("Windows 심볼릭 링크 권한 없음")
    found = list_dataset_images(img_dir)
    assert [p.name for p in found] == ["ok.png"]


def test_prepare_dataset_dry_run_and_atomic_write(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    src = tmp_path / "src"
    _save_img(src / "01.png", (832, 1216), (20, 30, 40))
    _save_img(src / "02.png", (1024, 1024), (40, 50, 60))
    cfg = _write_char_cfg(tmp_path / "char.json")
    out = tmp_path / "out_ds"

    fake_scores = {"1girl": 0.99, "solo": 0.98, "blue_hair": 0.95, "shirt": 0.80, "best_quality": 0.90}
    dry = prepare_dataset(
        input_dir=src,
        char_config_path=cfg,
        out_dir=out,
        repeats=10,
        dry_run=True,
        repo_root=repo,
        read_tags_fn=lambda _: fake_scores,
        general_tags=set(fake_scores.keys()),
    )
    assert dry["dry_run"] is True
    assert not out.exists()
    assert dry["preview"][0]["caption"].startswith("oc_alpha_v1, ")

    real = prepare_dataset(
        input_dir=src,
        char_config_path=cfg,
        out_dir=out,
        repeats=10,
        dry_run=False,
        repo_root=repo,
        read_tags_fn=lambda _: fake_scores,
        general_tags=set(fake_scores.keys()),
    )
    subset = Path(real["subset_dir"])
    assert subset.is_dir()
    assert (subset / "001_01.png").is_file()
    assert (subset / "001_01.txt").is_file()
    assert "blue hair" not in (subset / "001_01.txt").read_text(encoding="utf-8")
    assert (out / "dataset_summary.json").is_file()
