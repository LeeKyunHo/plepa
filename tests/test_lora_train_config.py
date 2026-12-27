"""오프라인 단위 테스트: train_config.py 및 train_lora.py."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from lora_tools.train_config import build_sdxl_train_config  # noqa: E402
from train_lora import build_train_command, parse_nvidia_smi_used_mib, run_train  # noqa: E402


def _make_dataset(tmp_path: Path, count: int = 20, repeats: int = 10) -> Path:
    ds = tmp_path / "ds"
    sub = ds / "img" / f"{repeats}_oc_v1"
    sub.mkdir(parents=True)
    for i in range(count):
        (sub / f"{i:03d}.png").write_bytes(b"png")
    return ds


def test_build_sdxl_train_config_standard_safe_and_rehearsal(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    ds = _make_dataset(tmp_path, count=20, repeats=10)
    out = tmp_path / "out"
    model = tmp_path / "base.safetensors"
    model.write_bytes(b"x")

    std = build_sdxl_train_config(
        base_model=model, dataset_dir=ds, output_dir=out, output_name="oc_v1", repo_root=repo, profile="standard",
    )
    assert std["estimate"]["total_steps"] == 2000
    assert "fp8_base_unet" not in std["train_toml"]
    assert "cache_text_encoder_outputs_to_disk = true" in std["train_toml"]
    assert "network_train_unet_only = true" in std["train_toml"]
    assert "save_state = true" in std["train_toml"]
    assert "num_repeats = 10" in std["dataset_toml"]

    safe = build_sdxl_train_config(
        base_model=model, dataset_dir=ds, output_dir=out, output_name="oc_v1", repo_root=repo, profile="safe_fp8",
    )
    assert "fp8_base_unet = true" in safe["train_toml"]

    reh = build_sdxl_train_config(
        base_model=model, dataset_dir=ds, output_dir=out, output_name="oc_reh", repo_root=repo, rehearsal_steps=20,
    )
    assert reh["estimate"]["total_steps"] == 20
    assert "max_train_steps = 20" in reh["train_toml"]
    assert "max_train_epochs" not in reh["train_toml"]
    assert "save_every_n_epochs" not in reh["train_toml"]
    assert "save_state = false" in reh["train_toml"]


def test_build_sdxl_train_config_safe_fp8_te(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    ds = _make_dataset(tmp_path, count=20, repeats=10)
    out = tmp_path / "out"
    model = tmp_path / "base.safetensors"
    model.write_bytes(b"x")

    te = build_sdxl_train_config(
        base_model=model,
        dataset_dir=ds,
        output_dir=out,
        output_name="oc_te",
        repo_root=repo,
        profile="safe_fp8_te",
        text_encoder_lr=2e-5,
        learning_rate=1e-4,
    )
    assert "network_train_unet_only = false" in te["train_toml"]
    assert "cache_text_encoder_outputs = false" in te["train_toml"]
    assert "cache_text_encoder_outputs_to_disk = false" in te["train_toml"]
    assert "fp8_base = true" in te["train_toml"]
    assert "fp8_base_unet" not in te["train_toml"]
    assert "text_encoder_lr = 2e-05" in te["train_toml"]
    assert "unet_lr = 0.0001" in te["train_toml"]
    assert "shuffle_caption = true" in te["dataset_toml"]
    assert "keep_tokens = 1" in te["dataset_toml"]
    assert any("safe_fp8_te" in w for w in te["warnings"])


def test_train_config_supports_multiple_subsets_and_blocks_repo_dataset(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    ds = tmp_path / "ds_multi"
    (ds / "img" / "5_oc_a").mkdir(parents=True)
    (ds / "img" / "10_oc_b").mkdir(parents=True)
    (ds / "img" / "5_oc_a" / "01.png").write_bytes(b"a")
    (ds / "img" / "10_oc_b" / "02.png").write_bytes(b"b")
    model = tmp_path / "base.safetensors"
    model.write_bytes(b"x")
    bundle = build_sdxl_train_config(
        base_model=model, dataset_dir=ds, output_dir=tmp_path / "out", output_name="oc_m", repo_root=repo,
    )
    assert bundle["dataset_toml"].count("[[datasets.subsets]]") == 2
    assert bundle["total_weighted_per_epoch"] == 15

    repo_ds = repo / "ds_inside"
    (repo_ds / "img" / "5_oc").mkdir(parents=True)
    (repo_ds / "img" / "5_oc" / "01.png").write_bytes(b"a")
    with pytest.raises(ValueError):
        build_sdxl_train_config(
            base_model=model, dataset_dir=repo_ds, output_dir=tmp_path / "out", output_name="oc_bad", repo_root=repo,
        )


def test_train_config_blocks_output_inside_repo(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    ds = _make_dataset(tmp_path, count=5, repeats=2)
    with pytest.raises(ValueError):
        build_sdxl_train_config(
            base_model=tmp_path / "b.safetensors",
            dataset_dir=ds,
            output_dir=repo / "lora_out",
            output_name="bad",
            repo_root=repo,
        )


def test_build_train_command_and_resume(tmp_path: Path):
    cmd, py_exe, script = build_train_command(
        trainer_dir=tmp_path / "trainer",
        dataset_toml=tmp_path / "ds.toml",
        train_toml=tmp_path / "tr.toml",
        resume_state=tmp_path / "state_dir",
    )
    assert cmd[0] == str(py_exe)
    assert cmd[1] == str(script)
    assert "--resume" in cmd
    assert str(tmp_path / "state_dir") in cmd


def test_parse_nvidia_smi_and_dry_run(tmp_path: Path):
    assert parse_nvidia_smi_used_mib("2183\n") == 2183
    assert parse_nvidia_smi_used_mib("N/A\n") is None
    repo = tmp_path / "repo"
    repo.mkdir()
    ds = _make_dataset(tmp_path, count=10, repeats=5)
    out = tmp_path / "out"
    res = run_train(
        dataset_dir=ds,
        output_dir=out,
        output_name="oc_dry",
        base_model=tmp_path / "missing.safetensors",
        trainer_dir=tmp_path / "no_trainer",
        dry_run=True,
        repo_root=repo,
    )
    assert res["dry_run"] is True
    assert res["estimate"]["total_steps"] == 500
    assert any("베이스 모델 파일 없음" in w for w in res["warnings"])
