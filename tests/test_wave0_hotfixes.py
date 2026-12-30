"""
tests/test_wave0_hotfixes.py
생성 기록(items 목록) 읽기와 캐릭터 저장·복제 때 모르는 칸까지 보존되는지 확인합니다.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

import plepa_engine.services.character_service as char_svc_mod
from plepa_engine.services.character_service import CharacterService
from plepa_engine.services.repository import Repository
from plepa_engine.services.schemas import CharacterSchema
from plepa_gui.pages.characters import build_updated_character_schema
from plepa_gui.pages.gallery import parse_manifest_items_map


def test_lightbox_manifest_list_items_parsing_no_crash():
    """_save_batch_manifest가 생성하는 list 형태 items 및 상위 timestamp를 크래시 없이 인덱싱해야 합니다."""
    raw_manifest = {
        "prefix": "aya",
        "roster": "campus",
        "timestamp": "2026-11-25T21:00:00",
        "items": [
            {"code": "000", "label": "평상", "seed": 123456, "success": True},
            {"code": "034", "label": "가슴에얼굴묻기", "seed": 987654, "timestamp": "2026-11-25T20:30:00"},
        ],
    }
    parsed = parse_manifest_items_map(raw_manifest)
    assert parsed["000"]["seed"] == 123456
    assert parsed["000"]["timestamp"] == "2026-11-25T21:00:00"
    assert parsed["034"]["seed"] == 987654
    assert parsed["034"]["timestamp"] == "2026-11-25T20:30:00"
    assert parse_manifest_items_map(None) == {}
    assert parse_manifest_items_map(["invalid"]) == {}


def test_character_gui_save_and_clone_preserve_extended_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """캐릭터 GUI 폼 저장 및 복제 마법사 실행 시 확장 필드와 미지 커스텀 키가 100% 보존되어야 합니다."""
    projects_dir = tmp_path / "projects"
    char_dir = projects_dir / "campus" / "characters"
    char_dir.mkdir(parents=True)
    monkeypatch.setattr(char_svc_mod, "PROJECTS_DIR", projects_dir)

    repo = Repository(backup_dir=tmp_path / "backups")
    svc = CharacterService(repo=repo)

    original_payload = {
        "prefix": "mai",
        "name": "하세가와 마이",
        "gender": "female",
        "faction": "faculty",
        "appearance": {
            "face_and_hair": "ash gray hair, eyeglasses",
            "physique": "petite, busty",
            "outfit": "white lab coat, turtleneck",
        },
        "lora": {"name": "mai_v1.safetensors", "weight": 0.75},
        "style_keywords": "masterpiece",
        "sdxl_positive": "masterpiece BREAK 1girl, eyeglasses, lab coat",
        "sdxl_nude_positive": "masterpiece BREAK 1girl, eyeglasses, bare skin",
        "sdxl_negative": "worst quality, lowres",
        "ref_weight": 0.65,
        "default_mode": "sdxl",
        "outfits": {
            "swimsuit": "black bikini",
            "bunny": "black bunny suit",
        },
        "profiles": {
            "casual": {"outfit": "knit sweater"},
        },
        "pose_restrictions": {
            "exclude": ["999"],
        },
        "signature_accessories": ["rimless eyeglasses"],
        "custom_extra_meta": {"voice_tone": "calm", "version": 2},
    }
    src_file = char_dir / "mai.json"
    src_file.write_text(json.dumps(original_payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # 1. GUI 폼 로드 -> 일부 필드 수정 -> build_updated_character_schema -> save_character 왕복 검증
    loaded_schema = CharacterSchema.model_validate(repo.read_json(src_file))
    form_fields = {
        "prefix": loaded_schema.prefix,
        "name": "하세가와 마이 (수정)",
        "gender": loaded_schema.gender,
        "is_adult": loaded_schema.is_adult,
        "face_and_hair": loaded_schema.appearance.face_and_hair,
        "physique": loaded_schema.appearance.physique,
        "outfit": loaded_schema.appearance.outfit,
        "lora_name": loaded_schema.lora.name or "",
        "lora_weight": loaded_schema.lora.weight,
        "style_keywords": loaded_schema.style_keywords,
        "sdxl_positive": loaded_schema.sdxl_positive or "",
        "sdxl_nude_positive": loaded_schema.sdxl_nude_positive or "",
        "sdxl_negative": loaded_schema.sdxl_negative or "",
    }
    updated_schema = build_updated_character_schema(loaded_schema, form_fields)
    saved_path = svc.save_character(roster="campus", char=updated_schema, original_file=src_file)
    saved_raw = repo.read_json(saved_path)

    assert saved_raw["name"] == "하세가와 마이 (수정)"
    assert saved_raw["ref_weight"] == 0.65 and saved_raw["default_mode"] == "sdxl", "본진 전용 칸도 그대로 남아야 합니다."
    assert saved_raw["sdxl_nude_positive"] == original_payload["sdxl_nude_positive"]
    assert saved_raw["outfits"] == original_payload["outfits"]
    assert saved_raw["profiles"] == original_payload["profiles"]
    assert saved_raw["pose_restrictions"] == original_payload["pose_restrictions"]
    assert saved_raw["signature_accessories"] == original_payload["signature_accessories"]
    assert saved_raw["faction"] == "faculty"
    assert saved_raw["custom_extra_meta"] == {"voice_tone": "calm", "version": 2}

    # 2. clone_character 복제 마법사 무손실 보존 검증
    cloned_path = svc.clone_character(
        src_prefix="mai",
        src_roster="campus",
        new_prefix="mai_alt",
        new_name="마이 변형",
        overrides={"appearance": {"physique": "slender"}},
    )
    cloned_raw = repo.read_json(cloned_path)
    assert cloned_raw["prefix"] == "mai_alt"
    assert cloned_raw["name"] == "마이 변형"
    assert cloned_raw["appearance"]["physique"] == "slender"
    assert cloned_raw["appearance"]["face_and_hair"] == "ash gray hair, eyeglasses"
    assert cloned_raw["sdxl_nude_positive"] == original_payload["sdxl_nude_positive"]
    assert cloned_raw["outfits"] == original_payload["outfits"]
    assert cloned_raw["pose_restrictions"] == original_payload["pose_restrictions"]
    assert cloned_raw["signature_accessories"] == original_payload["signature_accessories"]
    assert cloned_raw["custom_extra_meta"] == {"voice_tone": "calm", "version": 2}
