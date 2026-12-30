"""
tests/test_security_and_atomic_io.py
화면 API의 경로 탈출 차단과, 저장이 실패해도 원래 파일이 남는지 확인합니다.
"""

from __future__ import annotations

import io
from unittest.mock import MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image

from plepa_engine import comfy_client
from plepa_engine.services import genit_exporter
from plepa_engine.services.upscale_service import UpscaleService
from plepa_gui.api_routes import api_router


def _tiny_webp_bytes(color=(120, 40, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, "WEBP", quality=80)
    return buf.getvalue()


def test_gui_api_routes_path_traversal_roster_validation_and_undo(tmp_path, monkeypatch):
    """C1: plepa_gui/api_routes 로스터 인젝션(400), 파일 삭제 경로 탈출(403), 복원 실패(400) 검증."""
    from plepa_gui import api_routes

    monkeypatch.setattr(api_routes, "PROJECTS_DIR", tmp_path / "projects")
    api_routes.PROJECTS_DIR.mkdir(parents=True)

    app = FastAPI()
    app.include_router(api_router)
    client = TestClient(app)

    r_bad_roster = client.get("/api/assets/missing-summary?roster=../evil")
    assert r_bad_roster.status_code == 400

    r_bad_del = client.post("/api/assets/delete", json={"rel_path": "../../etc/passwd"})
    assert r_bad_del.status_code == 400

    r_bad_undo = client.post(
        "/api/assets/undo",
        json={"moved": [{"orig": str(tmp_path / "missing.webp"), "trash": str(tmp_path / "no_trash.webp")}]},
    )
    assert r_bad_undo.status_code == 400


def test_atomic_file_replacement_preserves_originals_on_failure(tmp_path, monkeypatch):
    """C2: upscale_service, genit_exporter, comfy_client 실패 시 기존 파일 손실 없음 검증."""
    # 1. UpscaleService 실패 시 기존 output_path 무손실 보존
    src_up = tmp_path / "in.webp"
    out_up = tmp_path / "out.webp"
    src_up.write_bytes(_tiny_webp_bytes())
    out_up.write_bytes(b"ORIGINAL_UPSCALE_DATA")

    mock_client = MagicMock()
    mock_client.check_connection.return_value = True
    mock_client.upload_image.return_value = "in.webp"
    mock_client.generate_image.side_effect = RuntimeError("simulated comfy failure")
    svc = UpscaleService(client=mock_client)

    with pytest.raises(RuntimeError):
        svc.upscale_file(src_up, output_path=out_up)
    assert out_up.read_bytes() == b"ORIGINAL_UPSCALE_DATA"
    assert not list(tmp_path.glob(".tmp_*"))

    # 2. GenitExporter.export_character 실패 시 기존 대상 에셋 무손실 보존
    proj_root = tmp_path / "projects"
    asset_src = proj_root / "custom" / "assets" / "aa" / "01_emotions" / "aa_A00_hi.webp"
    asset_src.parent.mkdir(parents=True)
    asset_src.write_bytes(b"NEW_ASSET_BYTES")

    dist_dir = tmp_path / "dist"
    existing_dest = dist_dir / "AA" / "A0.webp"
    existing_dest.parent.mkdir(parents=True)
    existing_dest.write_bytes(b"OLD_GENIT_BYTES")

    monkeypatch.setattr(genit_exporter, "PROJECTS_DIR", proj_root)
    monkeypatch.setattr(genit_exporter.shutil, "copy2", lambda *a, **kw: (_ for _ in ()).throw(OSError("copy interrupted")))

    exporter = genit_exporter.GenitExporter()
    with pytest.raises(OSError):
        exporter.export_character(roster="custom", char_prefix="aa", char_name="테스트", output_dir=dist_dir)
    assert existing_dest.read_bytes() == b"OLD_GENIT_BYTES"
    assert not list((dist_dir / "AA").glob("*.tmp"))

    # 3. comfy_client._atomic_replace_with_retry 재시도 및 원본 미삭제 교체 검증
    tmp_src = tmp_path / "new.tmp"
    dst_comfy = tmp_path / "final.webp"
    tmp_src.write_bytes(b"NEW_COMFY_DATA")
    dst_comfy.write_bytes(b"OLD_COMFY_DATA")

    real_replace = comfy_client.os.replace
    attempts = {"n": 0}

    def _flaky_replace(s, d):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise OSError("transient lock")
        return real_replace(s, d)

    monkeypatch.setattr(comfy_client.os, "replace", _flaky_replace)
    monkeypatch.setattr(comfy_client.time, "sleep", lambda *_: None)
    comfy_client._atomic_replace_with_retry(tmp_src, dst_comfy, retries=5)
    assert attempts["n"] == 3
    assert dst_comfy.read_bytes() == b"NEW_COMFY_DATA"
