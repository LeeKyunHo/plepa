"""작품별 포즈 팩 6단계: 팩 포즈 편집 거부(H17), 갤러리 그룹 칩·필터 영속성(H18), 생성 화면 팩 그룹 선택 회귀 테스트."""

import json

import pytest

import plepa_engine.config as config
from plepa_engine.services.pose_packs import PackReadOnlyError, build_pack_entries, validate_pack
from plepa_engine.services.pose_service import default_pose_service as ps
from plepa_gui.pages import pack_pose_choices as choices
from plepa_gui.pages.gallery_parts import filter_logic as fl
from plepa_gui.pages.gallery_parts.pack_filters import pack_section_select_options
from plepa_gui.pages.generate_sections import resolve_state_pose_codes
from plepa_gui.pages.pose_pack_view import ALL_GROUPS, UNGROUPED, codes_in_group, group_chip_options, pack_title

ROSTER = "guiwork"


def _item(**over):
    base = {
        "label": "인사", "prompt": "solo, waving", "outfit": "casual", "scene": "daily", "people": "solo",
        "background": "always", "background_id": "cafe", "orientation": "portrait", "censor": "none", "stability": "stable",
    }
    base.update(over)
    return base


# 코어 번호 대역으로 보면 감정·성인·로맨스 칩에 흩어질 코드들
PACK = {
    "pack": "gui", "version": 2, "outfit_slots": ["casual"], "backgrounds": {"cafe": "cozy cafe"},
    "poses": {
        "005": _item(group="대화 반응"),
        "080": _item(group="대화 반응", stability="unstable"),
        "065": _item(group="데이트"),
        "150": _item(group="데이트"),
        "209": _item(),
    },
}


@pytest.fixture
def db():
    validate_pack(PACK, "gui", 2)
    return build_pack_entries(PACK, "gui", 2)


@pytest.fixture
def pack_roster(tmp_path, monkeypatch, db):
    (tmp_path / ROSTER).mkdir()
    (tmp_path / ROSTER / "pose_pack.json").write_text(json.dumps({"pack": "gui", "version": 2}), encoding="utf-8")
    monkeypatch.setattr(config, "PROJECTS_DIR", tmp_path)
    real_load = ps.load_pose_db
    monkeypatch.setattr(ps, "load_pose_db", lambda engine="sdxl", path=None, roster=None: db if roster == ROSTER else real_load(engine=engine, path=path, roster=roster))
    return tmp_path


# ── H17 편집 거부(서비스) ──
def test_update_pose_rejected_for_pack_roster(pack_roster, monkeypatch):
    def _no_write(*a, **k):
        raise AssertionError("팩 작품에서 코어 포즈 DB에 쓰면 안 됨")

    monkeypatch.setattr(ps.repo, "write_json", _no_write)
    with pytest.raises(PackReadOnlyError, match="포즈 팩"):
        ps.update_pose(code="005", label="x", description="", roster=ROSTER)
    with pytest.raises(PackReadOnlyError):
        ps.set_pose_disabled("005", True, roster=ROSTER)


def test_update_pose_core_roster_not_blocked(pack_roster, monkeypatch):
    written = []
    monkeypatch.setattr(ps.repo, "read_json", lambda path: {"emotions": {"000": {"label": "a"}}})
    monkeypatch.setattr(ps.repo, "write_json", lambda path, data: written.append(data))
    monkeypatch.setattr(ps, "get_pose_details", lambda code: {"code": code})
    ps.update_pose(code="000", label="b", description="d", roster="plainwork")
    ps.update_pose(code="000", label="c", description="d")
    assert [w["emotions"]["000"]["label"] for w in written] == ["b", "c"]


# ── H17 읽기 전용 화면의 그룹 목록 ──
def test_pack_view_group_chips(db):
    chips = group_chip_options(db)
    assert chips == [(ALL_GROUPS, "전체", 5), ("대화 반응", "대화 반응", 2), ("데이트", "데이트", 2), (UNGROUPED, "미분류", 1)]
    assert codes_in_group(db, "데이트") == ["065", "150"]
    assert codes_in_group(db, UNGROUPED) == ["209"]
    assert pack_title(db) == "gui v2"


# ── H18 갤러리 그룹 칩 ──
def test_gallery_buckets_and_chips_use_groups(db):
    assert fl.resolve_pose_section_bucket("005", db["005"]) == "group:대화 반응", "번호(005=감정)로 나누면 안 됨"
    assert fl.resolve_pose_section_bucket("209", db["209"]) == "group:"
    chips = fl.get_available_section_chips(["005", "065"], db)
    assert chips == [("all", "전체", 2), ("group:대화 반응", "대화 반응", 1), ("group:데이트", "데이트", 1)]


def test_gallery_filter_by_group(db):
    state = {"status_filter": "all", "pose_section": "group:데이트"}
    assert fl.filter_matrix_pose_codes(state, {"existing_codes": [], "matched_codes_by_set": {}}, db) == ["065", "150"]


def test_persisted_group_filter_validated_against_current_pack(db):
    scope = {"all_poses": db, "set_options": {"all": "전체"}, "char_counts": {}}
    st = {}
    assert fl.apply_persisted_filter_state(st, {"pose_section": "group:데이트"}, scope) and st["pose_section"] == "group:데이트"
    st = {}
    fl.apply_persisted_filter_state(st, {"pose_section": "group:없는그룹"}, scope)
    assert "pose_section" not in st, "팩에 없는 그룹 키는 복원하지 않음"
    st = {}
    fl.apply_persisted_filter_state(st, {"pose_section": "emotions"}, scope)
    assert st["pose_section"] == "emotions", "기존 섹션 키 허용 규칙은 그대로"


def test_core_roster_rejects_group_key():
    core = ps.load_pose_db(engine="sdxl", roster=None)
    st = {}
    fl.apply_persisted_filter_state(st, {"pose_section": "group:데이트"}, {"all_poses": core, "set_options": {}, "char_counts": {}})
    assert "pose_section" not in st
    assert pack_section_select_options(core) is None


def test_picker_section_options_for_pack(db):
    assert pack_section_select_options(db) == {"all": "전체 그룹", "group:대화 반응": "대화 반응", "group:데이트": "데이트", "group:": "미분류"}


# ── 생성 화면: 팩 작품의 포즈 세트 선택 ──
def test_generate_set_options_for_pack(pack_roster):
    assert choices.pack_set_options(ROSTER) == {"all": "전체 (4종, 불안정 1종 제외)", "group:대화 반응": "대화 반응 (1종, 불안정 1종 제외)", "group:데이트": "데이트 (2종)"}
    assert choices.pack_set_options(ROSTER, include_unstable=True)["all"] == "전체 (5종)"
    assert choices.pack_set_options("plainwork") is None


def test_generate_set_options_core_fallback(pack_roster):
    core_ids = [s.id for s in ps.load_pose_sets()]
    assert list(choices.generate_set_options("plainwork", False, notify=False)) == core_ids


def test_resolve_state_pose_codes_pack_group(pack_roster):
    state = {"pose_selection_mode": "set", "selected_pose_set": "group:대화 반응", "roster": ROSTER, "engine": "sdxl", "custom_pose_expr": ""}
    assert resolve_state_pose_codes(state) == ["005"]
    state["include_unstable"] = True
    assert resolve_state_pose_codes(state) == ["005", "080"]
    state["selected_pose_set"] = "sample10"
    assert resolve_state_pose_codes(state) == [], "코어 세트 ID는 팩 작품에서 해석하지 않음(오류는 빈 목록)"
