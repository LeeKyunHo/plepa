"""작품별 포즈 팩 4단계: 포즈 표현식(섹션 별칭 거부·group:·불안정 제외)과 사전 점검, --include-unstable 동기화 회귀 테스트."""

import json

import pytest

from batch_generator import create_parser
from plepa_engine.precheck import PrecheckReport
from plepa_engine.precheck_pack import load_pack_for_precheck, run_pack_precheck, simulate_pack_combinations
from plepa_engine.services.schemas import CharacterSchema
from plepa_engine.services.generation_service import GENERATION_OPTION_SPECS, GenerationParams
from plepa_engine.services.pose_pack_selection import is_pack_db, pack_groups
from plepa_engine.services.pose_packs import build_pack_entries, validate_pack
from plepa_engine.services.pose_service import default_pose_service as ps


def _item(**over):
    base = {
        "label": "인사", "prompt": "solo, waving", "outfit": "casual", "scene": "daily", "people": "solo",
        "background": "always", "background_id": "cafe", "orientation": "portrait", "censor": "none", "stability": "stable",
    }
    base.update(over)
    return base


PACK = {
    "pack": "sel", "version": 1, "outfit_slots": ["casual", "date"],
    "backgrounds": {"cafe": "cozy cafe interior"},
    "poses": {
        "001": _item(group="대화 반응"),
        "002": _item(group="대화 반응", stability="unstable"),
        "003": _item(group="데이트", outfit="date"),
        "010": _item(group="데이트", stability="unstable"),
        "011": _item(outfit="default"),
        "012": _item(outfit="nude", scene="romance", censor="auto", background="none", background_id=None),
    },
}


@pytest.fixture(scope="module")
def db():
    validate_pack(PACK, "sel", 1)
    return build_pack_entries(PACK, "sel", 1)


def _resolve(expr, db, **kw):
    return ps.resolve_pose_codes(expr, db, roster="selwork", **kw)


# ── H14 포즈 표현식 ──
def test_all_excludes_unstable_by_default(db):
    assert is_pack_db(db)
    assert _resolve("all", db) == ["001", "003", "011", "012"]
    assert _resolve("all", db, include_unstable=True) == ["001", "002", "003", "010", "011", "012"]


def test_group_expression(db):
    assert pack_groups(db) == ["대화 반응", "데이트"]
    assert _resolve("group:대화 반응", db) == ["001"]
    assert _resolve("group:데이트", db, include_unstable=True) == ["003", "010"]
    with pytest.raises(ValueError, match="팩에 없는 그룹"):
        _resolve("group:없는그룹", db)


def test_range_excludes_unstable_but_single_code_does_not(db):
    assert _resolve("001..010", db) == ["001", "003"]
    assert _resolve("010", db) == ["010"], "코드를 하나씩 지정하면 불안정 포즈도 생성"
    assert _resolve("2", db) == ["002"]
    assert _resolve("001,010,group:데이트", db) == ["001", "010", "003"]


@pytest.mark.parametrize("expr", ["a", "b", "emotions", "h", "romance", "swim", "sample10", "D01..D03", "abc"])
def test_section_alias_and_sets_rejected(db, expr):
    with pytest.raises(ValueError, match="팩 작품에서는|숫자 코드만"):
        _resolve(expr, db)


def test_unknown_code_rejected(db):
    with pytest.raises(ValueError, match="팩에 없는 포즈 코드"):
        _resolve("099", db)


def test_core_db_unchanged_path():
    core = ps.load_pose_db(engine="sdxl", roster=None)
    assert not is_pack_db(core)
    assert _resolve("all", core) == ps.resolve_pose_codes("all", core, roster="selwork", include_unstable=True)


# ── H15 사전 점검 ──
def _schema(**over):
    data = {
        "prefix": "tst", "name": "Test", "gender": "female",
        "appearance": {"face_and_hair": "long black hair", "physique": "adult woman", "outfit": "white blouse"},
        "sdxl_positive": "1girl, solo, adult woman, long black hair, white blouse",
        "sdxl_negative": "lowres, bad hands",
        "outfits": {"casual": "grey hoodie, denim jeans", "date": "blue dress"},
    }
    data.update(over)
    return CharacterSchema(**data)


def test_precheck_passes_when_all_slots_present(db, tmp_path):
    rep = run_pack_precheck("selwork", PrecheckReport(roster="selwork"), [("selwork", _schema(), tmp_path / "tst.json")], db=db)
    assert [e for e in rep.errors if e.startswith(("[팩", "[포즈팩"))] == [], "가짜 캐릭터 JSON 형식 규칙 오류는 이 테스트 대상이 아님"
    assert rep.total_combinations_checked == len(db) and rep.total_poses == len(db)


def test_precheck_reports_missing_outfit_slot(db, tmp_path):
    char = _schema(outfits={"casual": "grey hoodie"}, profiles={"winter": {"outfits": {"casual": "wool coat"}}})
    rep = run_pack_precheck("selwork", PrecheckReport(roster="selwork"), [("selwork", char, tmp_path / "tst.json")], db=db)
    missing = [e for e in rep.errors if e.startswith("[팩의상]")]
    assert missing == ["[팩의상] tst:003 의상 칸 'date'가 캐릭터에 없습니다", "[팩의상] tst[winter]:003 의상 칸 'date'가 캐릭터에 없습니다"]


def test_precheck_nude_slot_consistency(db):
    from plepa_engine.models import CharacterConfig

    rep = PrecheckReport(roster="selwork")
    simulate_pack_combinations(CharacterConfig.from_dict(_schema().model_dump()), "tst", db, rep)
    assert not any("누드" in e for e in rep.errors)


def _write_pack(tmp_path, pin, pack=PACK):
    projects, packs = tmp_path / "projects", tmp_path / "pose_packs"
    (projects / "selwork").mkdir(parents=True)
    (projects / "selwork" / "pose_pack.json").write_text(json.dumps(pin), encoding="utf-8")
    (packs / "sel").mkdir(parents=True)
    (packs / "sel" / "v1.json").write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    return projects, packs


def test_precheck_loader_flags_unknown_override_and_draft(tmp_path):
    projects, packs = _write_pack(tmp_path, {"pack": "sel", "version": 1, "background_overrides": {"moon": "x", "cafe": "tea house"}})
    rep = PrecheckReport(roster="selwork")
    db = load_pack_for_precheck("selwork", rep, projects_dir=projects, packs_dir=packs)
    assert db is not None and db["001"].flags["pack"]["background_text"] == "tea house"
    assert any("'moon'" in e for e in rep.errors)
    assert any("초안" in w for w in rep.warnings)


def test_precheck_loader_reports_broken_pack(tmp_path):
    broken = dict(PACK, poses={"001": _item(scene="weird")})
    projects, packs = _write_pack(tmp_path, {"pack": "sel", "version": 1}, pack=broken)
    rep = PrecheckReport(roster="selwork")
    assert load_pack_for_precheck("selwork", rep, projects_dir=projects, packs_dir=packs) is None
    assert rep.errors and rep.errors[0].startswith("[포즈팩] selwork:")


# ── H16 --include-unstable 3자 동기화 ──
def test_include_unstable_option_synced():
    spec = next(s for s in GENERATION_OPTION_SPECS if s["field"] == "include_unstable")
    assert spec["cli_flag"] == "--include-unstable" and spec["default"] is False
    assert GenerationParams(character_expr="x", pose_expr="all").include_unstable is False
    assert create_parser().parse_args(["--include-unstable"]).include_unstable is True
