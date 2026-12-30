"""
tests/test_wave4b2_service_modules.py
Wave 4-B2: 서비스 레이어 4대 모듈 · workflow_templates · novelchat_validator 분해 후
핵심 불변식 회귀 테스트.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from PIL import Image

from plepa_engine.services.asset_helpers import restore_trash_bundle
from plepa_engine.services.asset_service import AssetService
from plepa_engine.services.generation_service import GenerationParams, GenerationService, default_generation_service
from plepa_engine.services.health_service import DiagnosticResult, HealthService, format_diagnostics_table
from plepa_engine.services.novelchat_validator import validate_novelchat_markdown
from plepa_engine.services.pose_service import SECTION_METADATA, default_pose_service


def test_generation_service_dryrun_and_manifest_isolation(tmp_path):
    """dry-run 매니페스트 무누수 및 mock 실행을 검증합니다."""
    out_root = tmp_path / "dry_out"
    dry_params = GenerationParams(
        character_expr="aya", pose_expr="000,034", roster="campus",
        dry_run=True, out_dir=str(out_root),
    )
    dry_results = default_generation_service.run_batch(dry_params, quiet=True)
    assert len(dry_results) == 2
    assert all(r.success for r in dry_results)
    assert not list(out_root.rglob("_batch_manifest.json"))

    mock_out = tmp_path / "mock_out"
    mock_params = GenerationParams(
        character_expr="aya", pose_expr="000", roster="campus",
        mock=True, overwrite=True, out_dir=str(mock_out),
    )
    mock_res = default_generation_service.run_batch(mock_params, quiet=True)
    assert len(mock_res) == 1 and mock_res[0].success and mock_res[0].image_path.is_file()
    manifests = list(mock_out.rglob("_batch_manifest.json"))
    assert len(manifests) == 1


def test_generation_service_mock_patch_forwarding(tmp_path):
    """generation_service.ComfyClient / validate_generated_image 패치가 generation/ 실행기에 전파되는지 검증."""
    calls = []

    class _FakeComfy:
        def __init__(self, host="127.0.0.1:8188"):
            self.host = host
        def check_connection(self):
            return True
        def session(self):
            return MagicMock(__enter__=lambda s: s, __exit__=lambda s, *a: False)
        def generate_image(self, workflow, output_path, **kwargs):
            Image.new("RGB", (64, 64), (180, 180, 180)).save(output_path, "WEBP")
            return output_path

    def _spy_validate(image, **kwargs):
        calls.append(kwargs)
        return True, "", {"persons": 2, "heads": 2, "faces": 1, "hands": 2}

    params = GenerationParams(
        character_expr="aya", pose_expr="109", roster="campus",
        overwrite=True, auto_qc=True, out_dir=str(tmp_path / "qc_out"),
    )
    with patch("plepa_engine.services.generation_service.ComfyClient", _FakeComfy), \
         patch("plepa_engine.services.generation_service.validate_generated_image", side_effect=_spy_validate):
        results = GenerationService().run_batch(params, quiet=True)

    assert len(results) == 1 and results[0].success and results[0].qc_passed
    assert len(calls) == 1
    assert calls[0]["is_two_person"] is True
    assert calls[0]["allow_partner_head"] is True


def test_pose_health_asset_and_novelchat_service_contracts(tmp_path):
    """PoseService, HealthService, AssetService, novelchat_validator 분해 후 계약을 검증합니다."""
    db = default_pose_service.load_pose_db(engine="sdxl", roster="campus")
    assert len(db) >= 175
    assert "emotions" in SECTION_METADATA
    assert len(default_pose_service.resolve_pose_codes("000..002", db, roster="campus")) == 3
    assert len(default_pose_service.resolve_pose_codes("sample10", db, roster="campus")) == 10

    results = HealthService().run_full_diagnostics(check_comfy=False)
    assert results and all(isinstance(r, DiagnosticResult) for r in results)
    assert "FAIL" not in {r.status for r in results}, [r.message for r in results if r.status == "FAIL"]
    table_str = format_diagnostics_table(results)
    assert "Unified System Health Diagnostics" in table_str

    # AssetService 스캔 및 휴지통 복원 계약 검증
    image_dir = tmp_path / "campus" / "assets" / "aya" / "01_normal"
    image_dir.mkdir(parents=True)
    for code in ("000", "001"):
        (image_dir / f"aya_{code}_테스트.webp").write_bytes(b"x")
    with patch("plepa_engine.services.asset_service.PROJECTS_DIR", tmp_path):
        assets = AssetService().list_character_assets("aya", roster="campus")
    assert [a["code"] for a in assets] == ["000", "001"]
    trash_f = tmp_path / "assets" / "_trash" / "t_000.webp"
    orig_f = tmp_path / "assets" / "t" / "t_000.webp"
    trash_f.parent.mkdir(parents=True, exist_ok=True)
    trash_f.write_bytes(b"RIFFtest")
    assert restore_trash_bundle([{"trash": str(trash_f), "original": str(orig_f)}], tmp_path) is True
    assert orig_f.is_file()

    # novelchat_validator 검증
    bad_md = "# Test\n## 1. [탭 1: 프로필]\n### 1-1.\n```\n제목\n```\n{{url}} [@id=x]"
    res = validate_novelchat_markdown(bad_md)
    assert res.passed is False
    assert any("젠잇" in e for e in res.errors)
