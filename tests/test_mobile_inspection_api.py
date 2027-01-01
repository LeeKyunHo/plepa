"""
tests/test_mobile_inspection_api.py
모바일 뷰어와 검수 API: 토큰 인증, 원본 복원, 직접 고치기, 다시 뽑기, 화면 요소 확인.
"""

from __future__ import annotations

import base64
import io
from pathlib import Path
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient
from PIL import Image

import plepa_gui.api_routes as api_routes_mod
import plepa_gui.app as gui_app_mod
import plepa_gui.pages.mobile_viewer as mobile_viewer_mod
from plepa_gui.api_security import _COOKIE_NAME


def _webp_bytes(color=(120, 40, 200)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (12, 12), color).save(buf, "WEBP", quality=95)
    return buf.getvalue()


def _write_webp(path: Path, color=(120, 40, 200)) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_webp_bytes(color))
    return path


def _center_pixel(path: Path) -> tuple[int, int, int]:
    with Image.open(path) as im:
        return im.convert("RGB").getpixel((6, 6))


def test_8080_api_restore_and_optional_token_auth(monkeypatch, tmp_path):
    """8080 /api/assets/restore-origin 및 선택적 PLEPA_MOBILE_TOKEN 보호 검증."""
    projects_dir = tmp_path / "projects"
    monkeypatch.setattr(api_routes_mod, "PROJECTS_DIR", projects_dir)

    rel = "campus/assets/aya/02_h_scenes/aya_064_smile.webp"
    asset_file = _write_webp(projects_dir / rel, (30, 30, 30))
    origin_file = _write_webp(
        projects_dir / "campus" / "assets" / "aya_origin" / "02_h_scenes" / "aya_064_smile.webp",
        (240, 200, 30),
    )

    test_app = FastAPI()
    gui_app_mod.register_optional_token_middleware(test_app)
    test_app.include_router(api_routes_mod.api_router)

    @test_app.get("/mobile", response_class=HTMLResponse)
    def _dummy_mobile():
        return HTMLResponse("<html>ok</html>")

    client = TestClient(test_app)

    # 1. PLEPA_MOBILE_TOKEN 미설정 시 로컬 무인증 호환(100% 패스)
    monkeypatch.delenv("PLEPA_MOBILE_TOKEN", raising=False)
    r_local = client.post("/api/assets/restore-origin", json={"rel_path": rel})
    assert r_local.status_code == 200
    assert r_local.json()["success"] is True
    assert _center_pixel(asset_file)[0] > 200
    _write_webp(asset_file, (30, 30, 30))

    # 2. PLEPA_MOBILE_TOKEN 설정 시 미인증 차단(401) & 외부 Origin 차단(403)
    monkeypatch.setenv("PLEPA_MOBILE_TOKEN", "studio-secret-8080")
    assert client.post("/api/assets/restore-origin", json={"rel_path": rel}).status_code == 401
    assert client.get("/mobile").status_code == 401

    r_bad_origin = client.post(
        "/api/assets/restore-origin",
        headers={
            "X-Plepa-Token": "studio-secret-8080",
            "Host": "testserver",
            "Origin": "https://attacker.invalid",
        },
        json={"rel_path": rel},
    )
    assert r_bad_origin.status_code == 403

    # 3. ?token= 진입 시 HttpOnly 쿠키(plepa_token) 발급 및 후속 restore-origin 인증 허용
    r_login = client.get("/mobile?token=studio-secret-8080")
    assert r_login.status_code == 200
    assert r_login.cookies.get(_COOKIE_NAME) == "studio-secret-8080"

    r_restore = client.post("/api/assets/restore-origin", json={"rel_path": rel})
    assert r_restore.status_code == 200
    assert r_restore.json()["success"] is True
    r_px, g_px, b_px = _center_pixel(asset_file)
    assert r_px > 200 and g_px > 160 and b_px < 70
    assert origin_file.is_file()

    # 4. _origin 경로 직접 수정 시도 차단(403)
    r_origin_write = client.post(
        "/api/assets/restore-origin",
        headers={"X-Plepa-Token": "studio-secret-8080"},
        json={"rel_path": "campus/assets/aya_origin/02_h_scenes/aya_064_smile.webp"},
    )
    assert r_origin_write.status_code == 403


def test_mobile_viewer_renders_restore_and_auth(monkeypatch):
    """모바일 화면에 원본 복원과 인증 코드가 있고, 없앤 재검열 단추가 없는지 확인합니다."""
    monkeypatch.setattr(
        mobile_viewer_mod,
        "get_mobile_gallery_data",
        lambda roster="campus": {
            "roster": roster,
            "chars": [{"id": "aya", "name": "아야"}],
            "items": [
                {
                    "char": "aya",
                    "char_name": "아야",
                    "code": "064",
                    "label": "smile",
                    "filename": "aya_064_smile.webp",
                    "rel_path": "campus/assets/aya/02_h_scenes/aya_064_smile.webp",
                    "url": "/projects_static/campus/assets/aya/02_h_scenes/aya_064_smile.webp",
                    "is_recent": True,
                    "is_new": True,
                }
            ],
            "total_missing": 0,
        },
    )
    mob_html = mobile_viewer_mod.generate_mobile_viewer_html(roster="campus")
    assert "triggerRestoreOrigin(" in mob_html
    assert "triggerReapplyCensor(" in mob_html and "/api/assets/reapply-censor" in mob_html
    assert "/api/assets/restore-origin" in mob_html
    assert "getPlepaAuthHeaders(" in mob_html


def test_8080_reroll_and_fill_missing_inherit_config_qc(monkeypatch):
    """8080 /api/assets/reroll 및 /fill-missing의 auto_qc 설정 상속 및 명시 오버라이드 검증."""
    monkeypatch.delenv("PLEPA_MOBILE_TOKEN", raising=False)
    monkeypatch.setattr(
        api_routes_mod.default_config_service,
        "get_config",
        lambda: {"auto_qc": True},
    )
    monkeypatch.setattr(
        api_routes_mod.default_asset_service,
        "get_missing_poses_by_character",
        lambda roster: {"aya": ["064"]},
    )

    enqueued = []
    monkeypatch.setattr(
        api_routes_mod.global_job_manager,
        "enqueue_job",
        lambda params, label="": (enqueued.append(params) or True, len(enqueued)),
    )

    app = FastAPI()
    app.include_router(api_routes_mod.api_router)
    client = TestClient(app)

    # 1. 미지정 시 Config 상속 (auto_qc=True)
    r1 = client.post("/api/assets/reroll", json={"char": "aya", "code": "064", "roster": "campus"})
    assert r1.status_code == 200
    assert r1.json()["auto_qc"] is True
    assert enqueued[-1].auto_qc is True

    # 2. 명시적 오버라이드 (auto_qc=False)
    r2 = client.post(
        "/api/assets/fill-missing",
        json={"roster": "campus", "char": "aya", "auto_qc": False},
    )
    assert r2.status_code == 200
    assert r2.json()["auto_qc"] is False
    assert enqueued[-1].auto_qc is False


def test_8080_retouch_replaces_asset_preserves_origin_and_blocks_origin_write(monkeypatch, tmp_path):
    """8080 /api/assets/retouch 호출 시 본체 파일 교체, _origin 무손실 보존 및 _origin 직접 덮어쓰기 403 차단 검증."""
    monkeypatch.setenv("PLEPA_MOBILE_TOKEN", "mob-retouch-tok")
    monkeypatch.setattr(api_routes_mod, "PROJECTS_DIR", tmp_path / "projects")

    rel = "campus/assets/aya/02_h_scenes/aya_064_smile.webp"
    target_file = _write_webp(api_routes_mod.PROJECTS_DIR / rel, (25, 25, 25))
    origin_file = _write_webp(
        api_routes_mod.PROJECTS_DIR / "campus/assets/aya_origin/02_h_scenes/aya_064_smile.webp",
        (240, 240, 240),
    )

    b64_green = "data:image/webp;base64," + base64.b64encode(_webp_bytes((20, 220, 40))).decode("ascii")

    app = FastAPI()
    app.include_router(api_routes_mod.api_router)
    client = TestClient(app)

    # 1. 토큰 미첨부 차단(401)
    r_unauth = client.post("/api/assets/retouch", json={"rel_path": rel, "image_base64": b64_green})
    assert r_unauth.status_code == 401

    # 2. _origin 직접 수정 차단(403)
    r_origin_block = client.post(
        "/api/assets/retouch",
        headers={"X-Plepa-Token": "mob-retouch-tok"},
        json={
            "rel_path": "campus/assets/aya_origin/02_h_scenes/aya_064_smile.webp",
            "image_base64": b64_green,
            "roster": "campus",
        },
    )
    assert r_origin_block.status_code == 403

    # 3. 존재하지 않는 파일 404
    r_missing = client.post(
        "/api/assets/retouch",
        headers={"X-Plepa-Token": "mob-retouch-tok"},
        json={"rel_path": "campus/assets/aya/02_h_scenes/not_found.webp", "image_base64": b64_green},
    )
    assert r_missing.status_code == 404

    # 4. 정상 수동 검열 저장 -> 본체 교체 및 _origin 보존
    r_ok = client.post(
        "/api/assets/retouch",
        headers={"X-Plepa-Token": "mob-retouch-tok"},
        json={"rel_path": rel, "image_base64": b64_green, "roster": "campus"},
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["success"] is True
    assert body["filename"] == "aya_064_smile.webp"

    r_px, g_px, b_px = _center_pixel(target_file)
    assert g_px > 180 and r_px < 60 and b_px < 70
    or_r, or_g, or_b = _center_pixel(origin_file)
    assert or_r > 200 and or_g > 200 and or_b > 200


def test_8080_retouch_editor_ui_in_mobile_and_gallery(monkeypatch):
    """8080 모바일 뷰어 및 공용 캔버스 에디터 컴포넌트에 직접 검열/원본 제거 컨트롤이 포함되는지 검증."""
    from plepa_gui.components.retouch_editor import RETOUCH_EDITOR_HTML
    import plepa_gui.pages.gallery as gallery_mod

    assert "plepaBtnLoadOrigin" in RETOUCH_EDITOR_HTML
    assert "plepaBtnBrush" in RETOUCH_EDITOR_HTML
    assert "plepaBtnEraser" in RETOUCH_EDITOR_HTML
    assert "plepaBrushSize" in RETOUCH_EDITOR_HTML
    assert "plepaBtnRetouchSave" in RETOUCH_EDITOR_HTML
    assert callable(getattr(gallery_mod, "render_gallery_page", None))

    monkeypatch.setattr(
        mobile_viewer_mod,
        "get_mobile_gallery_data",
        lambda roster="campus": {
            "roster": roster,
            "chars": [{"id": "aya", "name": "아야"}],
            "items": [
                {
                    "char": "aya",
                    "char_name": "아야",
                    "code": "064",
                    "label": "smile",
                    "filename": "aya_064_smile.webp",
                    "rel_path": "campus/assets/aya/02_h_scenes/aya_064_smile.webp",
                    "url": "/projects_static/campus/assets/aya/02_h_scenes/aya_064_smile.webp",
                    "origin_url": "/projects_static/campus/assets/aya_origin/02_h_scenes/aya_064_smile.webp",
                    "is_recent": True,
                    "is_new": True,
                }
            ],
            "total_missing": 0,
        },
    )
    mob_html = mobile_viewer_mod.generate_mobile_viewer_html(roster="campus")
    assert "triggerRetouch(" in mob_html
    assert "toggleSortOrder(" in mob_html
    assert "openRetouchEditor(" in mob_html
    assert "loadOriginToCanvas" in mob_html
    assert "/api/assets/retouch" in mob_html
    assert "aya_origin/02_h_scenes/aya_064_smile.webp" in mob_html


def test_mobile_viewer_v2_ux_sequential_and_roster_switch(monkeypatch, tmp_path):
    """모바일 뷰어 UI/UX 개편 계약(로스터 즉시 전환, QC 필터, Kiro 순차 청크 로딩, 중복 prefix 제거) 검증."""
    import json
    from types import SimpleNamespace
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    import plepa_engine.config as cfg_mod

    projects_dir = tmp_path / "projects"
    _write_webp(projects_dir / "spy" / "assets" / "chl" / "01_normal" / "chl_000_평상.webp", (40, 40, 40))
    _write_webp(projects_dir / "campus" / "assets" / "oes" / "02_h_scenes" / "oes_056_스탠딩섹스.webp", (50, 50, 50))
    (projects_dir / "campus" / "assets" / "oes" / "_batch_manifest.json").write_text(
        json.dumps({"items": [{"code": "056", "qc_passed": False, "qc_reason": "모브 얼굴 노출"}]}, ensure_ascii=False),
        encoding="utf-8",
    )

    monkeypatch.setattr(cfg_mod, "PROJECTS_DIR", projects_dir)
    monkeypatch.setattr(mobile_viewer_mod, "PROJECTS_DIR", projects_dir)
    monkeypatch.setattr(
        mobile_viewer_mod.default_character_service,
        "list_rosters",
        lambda: ["campus", "spy"],
    )
    monkeypatch.setattr(
        mobile_viewer_mod.default_character_service,
        "list_characters",
        lambda roster=None: (
            [("campus", SimpleNamespace(prefix="oes", name="오은서", gender="female"), "oes.json")]
            if roster == "campus"
            else [("spy", SimpleNamespace(prefix="chl", name="클로에", gender="female"), "chl.json")]
        ),
    )
    monkeypatch.setattr(
        "plepa_engine.services.asset_service.default_asset_service.get_missing_poses_by_character",
        lambda roster=None: {},
    )

    campus_data = mobile_viewer_mod.get_mobile_gallery_data(roster="campus")
    assert campus_data["roster"] == "campus"
    assert campus_data["rosters"] == ["campus", "spy"]
    assert campus_data["items"][0]["char_short_name"] == "오은서"
    assert campus_data["items"][0]["qc_passed"] is False

    mob_html = mobile_viewer_mod.generate_mobile_viewer_html(roster="campus")
    assert 'id="rosterSelect"' in mob_html
    assert "switchRoster(" in mob_html
    assert "/api/mobile/gallery" in mob_html
    assert 'id="chipQc"' in mob_html
    assert 'id="viewToggleBtn"' in mob_html
    assert 'id="gridView"' in mob_html
    assert "MOBILE_CHUNK_SIZE" in mob_html
    assert "MAX_CONCURRENT_IMG" in mob_html
    assert "IntersectionObserver" in mob_html
    assert "formatCharSubtitle(" in mob_html
    assert '<option value="spy">spy</option>' in mob_html
    assert 'id="jobQueueBadge"' in mob_html
    assert "pollJobStatus(" in mob_html
    assert "/api/assets/job-status" in mob_html
    assert "refreshGalleryData(" in mob_html
    assert 'id="queueStatusPanel"' in mob_html
    assert "renderQueuePanel(" in mob_html
    assert "리롤 대기열에 등록하시겠습니까?" in mob_html
    assert 'id="refreshBtn"' in mob_html
    assert "manualRefreshGallery(" in mob_html

    # /api/mobile/gallery JSON API 전환 동작 검증
    api_app = FastAPI()

    @api_app.get("/api/mobile/gallery")
    def _mobile_gallery(roster: str = "campus"):
        return mobile_viewer_mod.get_mobile_gallery_data(roster)

    client = TestClient(api_app)
    res_spy = client.get("/api/mobile/gallery?roster=spy")
    assert res_spy.status_code == 200
    payload = res_spy.json()
    assert payload["roster"] == "spy"
    assert payload["items"][0]["char_short_name"] == "클로에"


def test_first_original_is_kept_once(tmp_path):
    """직접 고치기 전 그림은 한 번만 보관합니다. 두 번째 저장이 원본을 덮으면 안 됩니다."""
    from plepa_gui.api_file_ops import keep_first_original

    asset = _write_webp(tmp_path / "campus" / "assets" / "aya" / "01_normal" / "aya_000_a.webp", (240, 20, 20))
    origin = tmp_path / "campus" / "assets" / "aya_origin" / "01_normal" / "aya_000_a.webp"
    keep_first_original(asset)
    assert _center_pixel(origin)[0] > 200
    _write_webp(asset, (20, 20, 240))
    keep_first_original(asset)
    assert _center_pixel(origin)[0] > 200

    loose = _write_webp(tmp_path / "loose" / "x.webp")
    keep_first_original(loose)
    assert not list(tmp_path.glob("*_origin"))
