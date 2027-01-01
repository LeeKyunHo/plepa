"""옛 `_origin` 보관본을 지우지 않고 옮기기, 재검열 흐름 유지, `_legacy` 제외 (가짜 임시 폴더만 사용)."""

from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from plepa_engine.models import GenerationResult, GenerationTarget
from plepa_engine.services import asset_scope
from plepa_engine.services.generation import runner
from plepa_engine.services.novelchat_exporter import NovelchatExporter
from plepa_engine.services.pose_storage import plan_pose_asset_renames
from plepa_gui.api_security import find_project_origin_for_asset

NAME = "hru_080_이름.webp"
TODAY = date.today().isoformat()


def _write(path: Path, data: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding="utf-8")
    return path


def _reroll(monkeypatch, assets: Path, *, required: bool, success: bool = True, new: str = "새 그림", sub: str = "02_h_scenes"):
    out, origin = assets / "hru" / sub / NAME, assets / "hru_origin" / sub
    target = GenerationTarget(code="080", section="h", label="이름", assembled_prompt="", is_nude=True, output_filename=NAME, seed=1)
    item = SimpleNamespace(
        code="080", pose=None, is_nude=True, out_path=out, legacy_path=out, sub_out_dir=out.parent,
        sub_origin_dir=origin, target=target, prefetched_prompt_id=None,
    )

    def draw(**kw):
        if success:
            _write(out, new)
        return GenerationResult(target=target, success=success, image_path=out, duration_sec=1.0)

    monkeypatch.setattr(runner, "execute_comfy_with_qc", draw)
    return runner.dispatch_pose_work_item(
        item=item, char=SimpleNamespace(prefix="hru", gender="female", sdxl_positive=""), plan=SimpleNamespace(client=None),
        existing_manifest_qc_failed=set(), validate_fn=None, quiet=True, actual_roster="work",
        params=SimpleNamespace(censor=False, censor_only=False, overwrite=True, dry_run=False, mock=False, auto_qc=False, retry_qc_failed=False),
        is_censor_req_fn=lambda **kw: required, apply_censor_fn=None,
    )


@pytest.fixture
def assets(tmp_path):
    return tmp_path / "projects" / "work" / "assets"


@pytest.mark.parametrize("sub", ["02_h_scenes", "ckpt_dress/02_h_scenes"])
def test_old_origin_moves_and_new_picture_can_be_recensored(assets, monkeypatch, sub):
    main = _write(assets / "hru" / sub / NAME, "옛 검열본")
    origin = _write(assets / "hru_origin" / sub / NAME, "옛 원본")
    assert _reroll(monkeypatch, assets, required=True, sub=sub).success
    archive = assets / "_legacy" / TODAY / "hru_origin" / sub / NAME
    assert archive.read_text(encoding="utf-8") == "옛 원본"
    assert main.read_text(encoding="utf-8") == origin.read_text(encoding="utf-8") == "새 그림"
    assert find_project_origin_for_asset(main, projects_dir=assets.parents[1]) == origin.resolve()

    assert _reroll(monkeypatch, assets, required=True, new="더 새 그림", sub=sub).success
    assert archive.read_text(encoding="utf-8") == "옛 원본"
    assert archive.with_name("hru_080_이름_2.webp").read_text(encoding="utf-8") == "새 그림"


def test_first_picture_of_censor_pose_gets_origin(assets, monkeypatch):
    _reroll(monkeypatch, assets, required=True)
    assert (assets / "hru_origin/02_h_scenes" / NAME).is_file() and not (assets / "_legacy").exists()


def test_exempt_pose_only_archives(assets, monkeypatch):
    flat = _write(assets / "hru_origin" / NAME, "옛 원본")
    _reroll(monkeypatch, assets, required=False)
    assert not flat.exists() and not (assets / "hru_origin/02_h_scenes" / NAME).exists()
    assert (assets / "_legacy" / TODAY / "hru_origin" / NAME).read_text(encoding="utf-8") == "옛 원본"


def test_failed_reroll_touches_nothing(assets, monkeypatch):
    origin = _write(assets / "hru_origin/02_h_scenes" / NAME, "옛 원본")
    _reroll(monkeypatch, assets, required=True, success=False)
    assert origin.read_text(encoding="utf-8") == "옛 원본" and not (assets / "_legacy").exists()


def test_locked_origin_keeps_old_backup_and_new_picture(assets, monkeypatch, capsys):
    origin = _write(assets / "hru_origin/02_h_scenes" / NAME, "옛 원본")

    def locked(*a):
        raise PermissionError("사용 중")

    monkeypatch.setattr(asset_scope.shutil, "move", locked)
    assert _reroll(monkeypatch, assets, required=True).success
    assert origin.read_text(encoding="utf-8") == "옛 원본" and "주의" in capsys.readouterr().out


ARCHIVES = ("_legacy/2027-01-01/hru", "hru/_legacy", "hru/_trash", "hru/_origin", "_trash")


def test_novelchat_export_skips_archives(assets):
    live = _write(assets / "hru/01_normal/hru_000_평상.webp", "x")
    for folder in (*ARCHIVES, "hru_origin/01_normal", "_legacy/2027-01-01/hru_origin"):
        _write(assets / folder / "hru_000_평상.webp", "x")
    found, _ = NovelchatExporter().collect_candidates("work", assets_dir=assets)
    assert [c.src_path for c in found] == [live]


def test_rename_skips_legacy_but_keeps_origin_paired(assets):
    main = _write(assets / "hru/01_normal/hru_000_평상.webp", "x")
    origin = _write(assets / "hru_origin/01_normal/hru_000_평상.webp", "x")
    for folder in ARCHIVES:
        _write(assets / folder / "hru_000_평상.webp", "x")
    plan = plan_pose_asset_renames(assets.parents[1], "000", "평상", "기본")
    assert {src for src, _ in plan} == {main, origin}
    assert {dst.name for _, dst in plan} == {"hru_000_기본.webp"}
