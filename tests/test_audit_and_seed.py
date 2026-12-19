"""
tests/test_audit_and_seed.py
1. sample10 포즈 세트 동적 해석 계약 검증
2. _batch_manifest.json 시드 병합 및 보존 검증
3. AssetService.audit_roster_assets() 동적 캐릭터 수 및 에셋 검증
4. CharacterService.list_rosters() 동적 디렉토리 탐색 계약 검증
"""

import json
from pathlib import Path
from plepa_engine.config import PROJECTS_DIR
from plepa_engine.models import CharacterConfig, GenerationResult, GenerationTarget
import plepa_engine.services.asset_service as asset_service_mod
from plepa_engine.services.asset_service import default_asset_service
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.generation_service import GenerationParams, default_generation_service
from plepa_engine.services.pose_service import default_pose_service


def test_sample10_pose_resolution():
    """sample10 포즈 세트가 pose_sets.json에 정의된 코드들과 1:1로 일치하게 해석되고 DB에 모두 존재하는지 동적 검증."""
    db = default_pose_service.load_pose_db(engine="sdxl", roster="campus")
    pose_sets = default_pose_service.load_pose_sets()
    sample10 = next((s for s in pose_sets if s.id == "sample10"), None)
    assert sample10 is not None, "pose_sets.json에 sample10 세트가 존재해야 합니다."

    resolved = default_pose_service.resolve_pose_codes("sample10", db)
    expected = [c for c in sample10.codes if c in db]
    assert resolved == expected, f"sample10 해석 불일치: {resolved} != {expected}"
    assert len(resolved) == len(sample10.codes), "sample10의 모든 코드가 DB에 유효하게 존재해야 합니다."


def test_audit_roster_assets(monkeypatch, tmp_path):
    """audit_roster_assets가 등록된 캐릭터 수와 정확히 일치하는 리포트를 생성하는지 동적 검증."""
    campus_chars = default_character_service.list_characters("campus")
    chars_dir = tmp_path / "campus" / "characters"
    chars_dir.mkdir(parents=True)
    for _, char, path in campus_chars:
        (chars_dir / path.name).write_bytes(path.read_bytes())
        for folder, count in ((char.prefix, 3), (f"{char.prefix}_origin", 1)):
            image_dir = tmp_path / "campus" / "assets" / folder / "01_normal"
            image_dir.mkdir(parents=True)
            for code in ("000", "001", "002")[:count]:
                (image_dir / f"{char.prefix}_{code}_테스트.webp").write_bytes(b"x")
    monkeypatch.setattr(asset_service_mod, "PROJECTS_DIR", tmp_path)
    reports = default_asset_service.audit_roster_assets("campus")
    assert len(reports) == len(campus_chars), (
        f"리포트 수({len(reports)})가 실제 등록된 캐릭터 수({len(campus_chars)})와 일치해야 합니다."
    )
    for r in reports:
        assert "prefix" in r
        assert "name" in r
        assert "present_count" in r
        assert "origin_count" in r
        assert r["present_count"] == 3
        assert r["origin_count"] == 1


def test_manifest_seed_merge(tmp_path: Path):
    """_batch_manifest.json 저장 시 이전 포즈 기록 및 시드가 보존되고 병합되는지 검증."""
    char = CharacterConfig.from_dict({
        "prefix": "seed_test",
        "name": "시드 테스트",
        "appearance": {"face_and_hair": "a", "physique": "b", "outfit": "c"}
    })
    params = GenerationParams(character_expr="seed_test")

    t0 = GenerationTarget(
        code="T00", section="emotions", label="평상",
        assembled_prompt="prompt 0", is_nude=False,
        output_filename="seed_test_T00_평상.webp", seed=12345
    )
    r0 = GenerationResult(target=t0, success=True, duration_sec=1.0)
    default_generation_service._save_batch_manifest(tmp_path, char, "default", params, [r0])

    manifest_file = tmp_path / "_batch_manifest.json"
    assert manifest_file.exists()
    with open(manifest_file, "r", encoding="utf-8") as f:
        data1 = json.load(f)
    assert len(data1["items"]) == 1
    assert data1["items"][0]["code"] == "T00"
    assert data1["items"][0]["seed"] == 12345

    t2 = GenerationTarget(
        code="T02", section="emotions", label="기쁨",
        assembled_prompt="prompt 2", is_nude=False,
        output_filename="seed_test_T02_기쁨.webp", seed=67890
    )
    r2 = GenerationResult(target=t2, success=True, duration_sec=1.2)
    default_generation_service._save_batch_manifest(tmp_path, char, "default", params, [r2])

    with open(manifest_file, "r", encoding="utf-8") as f:
        data2 = json.load(f)
    assert len(data2["items"]) == 2, f"기존 포즈가 보존되지 않음: {len(data2['items'])}"
    items_by_code = {it["code"]: it for it in data2["items"]}
    assert items_by_code["T00"]["seed"] == 12345
    assert items_by_code["T02"]["seed"] == 67890


def test_list_rosters_and_all_flag():
    """CharacterService.list_rosters()가 status=legacy 분리를 준수하며 활성/전체 로스터를 정확히 조회하는지 검증."""
    active_rosters = default_character_service.list_rosters()
    all_rosters = default_character_service.list_rosters(include_legacy=True)
    assert isinstance(active_rosters, list)

    expected_all = [
        d.name for d in sorted(PROJECTS_DIR.iterdir())
        if d.is_dir() and (d / "characters").is_dir() and any((d / "characters").glob("*.json"))
    ]
    for exp in expected_all:
        assert exp in all_rosters, f"로스터 '{exp}'가 list_rosters(include_legacy=True)에서 누락되었습니다."

    for legacy_name in ("default", "murim"):
        assert legacy_name not in active_rosters, f"legacy 로스터 '{legacy_name}'가 기본 활성 목록에 포함되었습니다."
        assert legacy_name in all_rosters, f"legacy 로스터 '{legacy_name}'가 include_legacy=True 목록에 없습니다."
        assert default_character_service.is_legacy_roster(legacy_name) is True
        # 명시적 로스터 지정 조회는 하위 호환성으로 그대로 동작해야 함
        assert len(default_character_service.list_characters(roster=legacy_name)) > 0
