"""
tests/test_asset_pose_alignment.py
이미지 파일과 포즈 목록(포즈 DB·events.json·포즈 팩)의 정합성 검사.
- 작품 점검: 이미지가 있는 활성 작품을 스스로 찾아 미식별·중복·이름표 불일치를 검사
- 프로그램 점검: 포즈 목록이 바뀌면 검수기가 코드 수정 없이 따라오는지 예시 작품으로 확인
"""

import json
import warnings
from typing import Any, List

import pytest

from plepa_engine.config import PROJECTS_DIR, SDXL_POSE_DB_PATH
from plepa_engine.services.asset_label_match import pack_label_map
from plepa_engine.services.asset_service import default_asset_service
from plepa_engine.services.character_service import default_character_service
import scripts.audit_asset_alignment as audit_mod
from scripts.audit_asset_alignment import (
    audit_character_alignment,
    load_full_pose_catalog,
    normalize_label_for_comparison,
)


# 품질을 확정한 작품은 어긋난 이미지가 하나라도 있으면 실패로, 작업 중인 작품은 경고로 알린다.
CONFIRMED_WORKS = ("campus", "ykn")


def _characters_with_images(roster: str) -> List[Any]:
    return [
        char for _, char, _ in default_character_service.list_characters(roster)
        if any((PROJECTS_DIR / roster / "assets" / char.prefix).glob("**/*.webp"))
    ]


@pytest.mark.works
@pytest.mark.parametrize("roster", default_character_service.list_rosters())
def test_images_match_pose_list(roster):
    """미식별·중복·이름표 불일치 이미지가 없고, 분류 합계가 포즈 목록 수와 맞는지 작품마다 검사한다."""
    chars = _characters_with_images(roster)
    if not chars:
        pytest.skip(f"[{roster}] 아직 만든 이미지가 없음")
    problems = []
    is_pack_work = pack_label_map(roster) is not None
    for char in chars:
        if is_pack_work:  # 팩 작품은 공용 포즈가 아니라 팩 이름표와 비교한다(갤러리와 같은 기준)
            assets = default_asset_service.list_character_assets(char.prefix, roster=roster)
            problems += [f"옛 이미지 {a['path'].name}" for a in assets if a.get("stale")]
            continue
        gender = char.gender or "female"
        catalog = load_full_pose_catalog(roster, gender=gender)
        rep = audit_character_alignment(roster, char.prefix, gender=gender, catalog=catalog)

        for leg in rep["legacy_compatible"]:
            aliases = [normalize_label_for_comparison(a) for a in catalog[leg["code"]].get("aliases", [])]
            assert normalize_label_for_comparison(leg["actual_label"]) in aliases, f"선언되지 않은 옛 이름표: {leg}"
        counted = rep["matched_count"] + sum(len(rep[k]) for k in ("legacy_compatible", "mismatches", "missing_poses"))
        extra_files = sum(len(d["files"]) - 1 for d in rep["duplicates"])
        assert counted - extra_files == len(catalog), f"[{roster}/{char.prefix}] 분류 합계가 포즈 목록 수와 다릅니다."

        problems += [f"미식별 {o['filename']} ({o['reason']})" for o in rep["orphan_files"]]
        problems += [f"중복 {d['code']}: {', '.join(d['files'])}" for d in rep["duplicates"]]
        problems += [f"이름표 {m['filename']} (목록: {m['expected_label']})" for m in rep["mismatches"]]

    if problems and roster in CONFIRMED_WORKS:
        pytest.fail(f"[{roster}] 어긋난 이미지 {len(problems)}건:\n" + "\n".join(problems[:30]))
    if problems:
        warnings.warn(f"[{roster}] 정리가 필요한 이미지 {len(problems)}건 (예: {problems[0]})", stacklevel=1)


def test_dynamic_pose_db_sync_contract(monkeypatch, tmp_path):
    """
    포즈 데이터베이스 내용이 동적으로 변경(새 포즈 추가, 라벨 변경, 삭제 등)되었을 때
    검수기(audit_asset_alignment)가 코드 수정 없이 100% 실시간으로 연동되는지 계약 검증.
    """
    # 1. 원본 DB 카탈로그 기준
    original_catalog = load_full_pose_catalog("campus", gender="female")
    assert "000" in original_catalog
    original_label_000 = original_catalog["000"]["label"]

    # 2. 포즈 DB에 신규 포즈(999) 및 기존 라벨 변경이 발생했다고 가정한 가상 DB 생성
    with open(SDXL_POSE_DB_PATH, "r", encoding="utf-8") as f:
        mock_db = json.load(f)

    mock_db["emotions"]["999"] = {
        "label": "동적테스트표정",
        "prompt": "dynamic test expression",
        "description": "DB 변경 연동 실시간 검증용"
    }
    mock_db["emotions"]["000"]["label"] = "평상_수정된라벨"

    # 3. 변경된 DB를 주입하여 카탈로그 생성
    updated_catalog = load_full_pose_catalog("campus", gender="female", custom_db_data=mock_db)

    # 4. 검증: 코드 수정 없이 새 포즈 999가 즉시 포함되고, 000의 라벨이 즉시 반영되어야 함
    assert "999" in updated_catalog, "포즈 DB에 추가된 999번 포즈가 검수 카탈로그에 즉시 반영되어야 합니다."
    assert updated_catalog["999"]["label"] == "동적테스트표정"
    assert updated_catalog["000"]["label"] == "평상_수정된라벨"
    assert updated_catalog["000"]["label"] != original_label_000

    image = tmp_path / "campus" / "assets" / "aya" / "01_normal" / f"aya_000_{original_label_000}.webp"
    image.parent.mkdir(parents=True)
    image.write_bytes(b"x")
    monkeypatch.setattr(audit_mod, "PROJECTS_DIR", tmp_path)

    # 5. 캐릭터 검수 시 999번이 미생성 누락 포즈로 즉시 자동 적발되는지 검증
    rep = audit_character_alignment(
        roster="campus",
        prefix="aya",
        gender="female",
        catalog=updated_catalog
    )
    missing_codes = [mp["code"] for mp in rep["missing_poses"]]
    assert "999" in missing_codes, "DB에 신규 추가된 999번 포즈가 누락 포즈 검수 항목에 실시간 연동되어야 합니다."
    
    # 000번 라벨이 바뀌었으므로 파일명(aya_000_평상)과 불일치(mismatch)로 즉시 자동 감지되는지 검증
    mismatched_codes = [m["code"] for m in rep["mismatches"]]
    assert "000" in mismatched_codes, "DB 라벨 변경 시 검수기가 파일명 불일치를 실시간 자동 감지해야 합니다."
