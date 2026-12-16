"""작품별 포즈 팩: 선택 필드 characters(캐릭터 전용 포즈) 검증·전달·필터·사전 점검 회귀 테스트."""

from types import SimpleNamespace

import pytest

from plepa_engine.pipeline.pack_rules import pack_allows_character, pack_characters, pack_meta
from plepa_engine.precheck import PrecheckReport
from plepa_engine.precheck_pack import simulate_pack_combinations
from plepa_engine.services.pose_packs import PosePackError, build_pack_entries, validate_pack
from plepa_engine.services.pose_service import default_pose_service as ps


def _item(**over):
    base = {
        "label": "인사", "prompt": "solo, waving", "outfit": "default", "scene": "daily", "people": "solo",
        "background": "none", "orientation": "portrait", "censor": "none", "stability": "stable",
    }
    base.update(over)
    return base


def _pack(**poses):
    return {"pack": "chr", "version": 1, "backgrounds": {}, "poses": poses}


def test_characters_valid_and_meta_passthrough():
    data = _pack(**{"001": _item(), "201": _item(characters=["ria"]), "211": _item(characters=["ria", "vel"])})
    assert validate_pack(data, "chr", 1) == []
    db = build_pack_entries(data, "chr", 1)
    assert pack_characters(db["001"]) is None and "characters" not in pack_meta(db["001"])
    assert pack_characters(db["201"]) == ("ria",)
    assert pack_characters(db["211"]) == ("ria", "vel")


def test_characters_schema_errors():
    for bad in ([], "ria", ["Ria"], [1], ["ria ", "x"]):
        with pytest.raises(PosePackError, match="characters"):
            validate_pack(_pack(**{"201": _item(characters=bad)}), "chr", 1)


def test_pack_codes_ignore_core_numeric_bands():
    codes = {c: _item() for c in ("101", "133", "150", "201", "249")}
    db = build_pack_entries(_pack(**codes), "chr", 1)
    girl = SimpleNamespace(prefix="ria", gender="female")
    assert all(ps.is_pose_allowed_for_character(db[c], girl, roster="w", code=c) for c in codes)


def test_allows_character_semantics():
    db = build_pack_entries(_pack(**{"001": _item(), "201": _item(characters=["ria"])}), "chr", 1)
    assert pack_allows_character(db["001"], "vel") and pack_allows_character(db["001"], None)
    assert pack_allows_character(db["201"], "ria") and pack_allows_character(db["201"], "RIA")
    assert not pack_allows_character(db["201"], "vel") and not pack_allows_character(db["201"], None)
    assert pack_allows_character(None, "any")  # 코어 포즈(엔트리 없음)는 영향 없음


def test_resolver_filters_by_prefix_and_core_unaffected():
    db = build_pack_entries(_pack(**{"001": _item(), "201": _item(characters=["ria"])}), "chr", 1)
    ria, vel = SimpleNamespace(prefix="ria", gender="female"), SimpleNamespace(prefix="vel", gender="female")
    assert ps.is_pose_allowed_for_character(db["201"], ria, roster="w", code="201")
    assert not ps.is_pose_allowed_for_character(db["201"], vel, roster="w", code="201")
    assert ps.is_pose_allowed_for_character(db["001"], vel, roster="w", code="001")
    assert ps.is_pose_allowed_for_character(SimpleNamespace(code="001", flags={}), vel, roster="w", code="001")


def test_precheck_skips_other_characters_poses():
    db = build_pack_entries(_pack(**{"001": _item(), "201": _item(characters=["ria"])}), "chr", 1)
    cfg = SimpleNamespace(prefix="vel")
    report = PrecheckReport(roster="w")
    simulate_pack_combinations(cfg, "vel", db, report)
    assert report.total_combinations_checked == 1  # 001만 점검, ria 전용 201은 제외
