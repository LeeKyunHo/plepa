"""작품별 생성 기본값(projects/<작품>/generation.json) 검증."""

import json

from plepa_engine.pipeline import assembly
from plepa_engine.services import project_generation as pg


def _write(tmp_path, roster, data):
    d = tmp_path / roster
    d.mkdir(parents=True)
    (d / "generation.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_project_overrides_global_and_other_project_keeps_global(tmp_path, monkeypatch):
    monkeypatch.setattr(pg, "PROJECTS_DIR", tmp_path)
    _write(tmp_path, "spy", {"anima_ckpt": "other_anima.safetensors", "anima_cfg": 6.0, "artist_tags": "ON", "unknown": 1, "sdxl_steps": 22})
    conf = {"anima_ckpt": "nova_anima.safetensors", "anima_cfg": 4.0, "anima_steps": 24}

    spy = pg.effective_generation_config(conf, "spy")
    assert spy["anima_ckpt"] == "other_anima.safetensors"
    assert spy["anima_cfg"] == 6.0
    assert spy["anima_steps"] == 24
    assert spy["artist_tags"] == "on"
    assert "unknown" not in spy and "sdxl_steps" not in spy

    other = pg.effective_generation_config(conf, "dungeon_tavern")
    assert other == conf
    assert conf["anima_ckpt"] == "nova_anima.safetensors"  # 전역 설정 원본은 바뀌지 않음


def test_broken_or_invalid_values_are_ignored(tmp_path, monkeypatch):
    monkeypatch.setattr(pg, "PROJECTS_DIR", tmp_path)
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "generation.json").write_text("{not json", encoding="utf-8")
    assert pg.load_project_generation("bad") == {}
    _write(tmp_path, "odd", {"artist_tags": "maybe", "anima_ckpt": ""})
    assert pg.load_project_generation("odd") == {}
    assert pg.load_project_generation("") == {}


def test_artist_tag_env_overrides_project_setting(monkeypatch):
    monkeypatch.delenv("PLEPA_ARTIST_TAGS", raising=False)
    assert assembly._artist_tag_mode("on") == "on"
    assert assembly._artist_tag_mode("") == ""
    monkeypatch.setenv("PLEPA_ARTIST_TAGS", "off")
    assert assembly._artist_tag_mode("on") == "off"


def test_config_badge_follows_project_settings(monkeypatch):
    """생성 화면의 설정 표시줄은 작품 설정의 스텝·CFG를 보여 줍니다."""
    from plepa_gui.pages import generate_sections as sections

    monkeypatch.setattr(sections.default_config_service, "get_config", lambda: {"anima_steps": 24, "anima_cfg": 4.0})
    monkeypatch.setattr(sections, "effective_generation_config",
                        lambda conf, roster: {**conf, "anima_steps": 22, "anima_cfg": 6.0} if roster == "spy" else dict(conf))
    assert "CFG 6.0 | 22스텝" in sections.format_config_badge_text("spy")
    assert "CFG 4.0 | 24스텝" in sections.format_config_badge_text("dungeon_tavern")
