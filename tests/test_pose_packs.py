"""작품별 포즈 팩 로더·검증·버전 고정·불러오기 분기 회귀 테스트 (임시 폴더의 가짜 팩 사용)."""

import json
from pathlib import Path

import pytest

from plepa_engine.pipeline import pack_rules
from plepa_engine.services.pose_packs import (
    LOCK_FILE_NAME,
    PosePackError,
    file_sha256,
    load_pinned_pack_entries,
    read_pack_pin,
    validate_pack,
)
from plepa_engine.services.pose_storage import load_pose_db_entries
from plepa_engine.services.repository import Repository


def _pose(**over):
    base = {
        "label": "인사", "prompt": "solo, waving", "outfit": "casual",
        "scene": "daily", "people": "solo", "background": "always", "background_id": "street",
        "orientation": "portrait", "censor": "none", "stability": "stable", "group": "대화",
    }
    base.update(over)
    return base


def _pack(poses=None, pack="test_pack", version=1):
    return {
        "pack": pack, "version": version, "world": "modern",
        "outfit_slots": ["casual", "date"],
        "backgrounds": {"street": "city street"},
        "poses": poses if poses is not None else {"001": _pose(), "080": _pose(label="산책", outfit="date")},
    }


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    return path


@pytest.fixture
def env(tmp_path):
    data_dir = tmp_path / "data"
    core = _write(data_dir / "sdxl_pose_database.json", {"emotions": {"000": {"label": "기본", "sdxl_prompt": "smile"}}})
    _write(data_dir / "themes" / "spy_actions.json", {"spy_actions": {"S01": {"label": "첩보", "sdxl_prompt": "spy"}}})
    projects = tmp_path / "projects"
    (projects / "plain").mkdir(parents=True)
    _write(projects / "packed" / "pose_pack.json", {"pack": "test_pack", "version": 1})
    _write(projects / "packed" / "events.json", {"daily_events": {"051": {"label": "이벤트", "sdxl_prompt": "event"}}})
    _write(data_dir / "pose_packs" / "test_pack" / "v1.json", _pack())
    return {"root": tmp_path, "data": data_dir, "core": core, "projects": projects, "packs": data_dir / "pose_packs"}


def _load(env, roster):
    return load_pose_db_entries(
        Repository(backup_dir=env["root"] / "bak"), env["core"], "sdxl", roster,
        env["projects"], env["data"] / "themes", env["root"],
    )


def test_packed_roster_loads_only_pack_poses(env):
    db = _load(env, "packed")
    assert sorted(db) == ["001", "080"]
    assert all(e.section == "pack" for e in db.values())
    assert db["080"].required_outfit == "date"


def test_unpinned_roster_keeps_legacy_merge(env):
    db = _load(env, "plain")
    assert {"000", "S01"} <= set(db)
    assert not any(pack_rules.is_pack_pose(e) for e in db.values())


def test_pack_meta_exposed_through_flags(env):
    pose = _load(env, "packed")["001"]
    meta = pack_rules.pack_meta(pose)
    assert meta["id"] == "test_pack" and meta["version"] == 1 and meta["group"] == "대화"
    assert pack_rules.pack_scene(pose) == "daily"
    assert pack_rules.pack_orientation(pose) == "portrait"
    assert pack_rules.pack_censor(pose) == "none"
    assert pack_rules.pack_is_nude(pose) is False


def test_pack_rules_return_none_for_core_pose(env):
    pose = _load(env, "plain")["000"]
    for fn in (pack_rules.pack_scene, pack_rules.pack_censor, pack_rules.pack_orientation, pack_rules.pack_is_nude):
        assert fn(pose) is None


@pytest.mark.parametrize("field", ["scene", "people", "background", "outfit", "orientation", "censor", "stability", "label", "prompt"])
def test_missing_required_field_rejected(field):
    pose = _pose()
    del pose[field]
    with pytest.raises(PosePackError, match=field):
        validate_pack(_pack({"001": pose}), "test_pack", 1)


@pytest.mark.parametrize("field,value", [("scene", "nsfw"), ("orientation", "square"), ("censor", "maybe"), ("stability", "ok")])
def test_invalid_choice_rejected(field, value):
    with pytest.raises(PosePackError, match=field):
        validate_pack(_pack({"001": _pose(**{field: value})}), "test_pack", 1)


@pytest.mark.parametrize("pose,needle", [
    (_pose(outfit="ballgown"), "의상 칸"),
    (_pose(background_id="moon"), "background_id"),
    (_pose(background_id=None), "background_id"),
])
def test_reference_errors_rejected(pose, needle):
    with pytest.raises(PosePackError, match=needle):
        validate_pack(_pack({"001": pose}), "test_pack", 1)


def test_bad_code_format_rejected():
    with pytest.raises(PosePackError, match="3자리"):
        validate_pack(_pack({"V01": _pose()}), "test_pack", 1)


def test_builtin_slots_and_no_background_allowed():
    poses = {"001": _pose(outfit="swimsuit"), "002": _pose(outfit="nude", background="none", background_id=None)}
    assert validate_pack(_pack(poses), "test_pack", 1) == []


def test_pin_and_file_identity_must_match():
    with pytest.raises(PosePackError, match="version"):
        validate_pack(_pack(version=2), "test_pack", 1)
    with pytest.raises(PosePackError, match="pack"):
        validate_pack(_pack(pack="other"), "test_pack", 1)


def test_odd_scene_censor_combo_warns_not_blocks():
    warns = validate_pack(_pack({"001": _pose(scene="adult", censor="none")}), "test_pack", 1)
    assert len(warns) == 1 and "001" in warns[0]


def test_published_pack_modification_detected(env):
    v1 = env["packs"] / "test_pack" / "v1.json"
    _write(env["packs"] / LOCK_FILE_NAME, {"test_pack/v1.json": file_sha256(v1)})
    assert load_pinned_pack_entries(env["projects"], env["packs"], "packed") is not None
    v1.write_text(v1.read_text(encoding="utf-8").replace("solo, waving", "solo, bowing"), encoding="utf-8")
    with pytest.raises(PosePackError, match="새 버전"):
        load_pinned_pack_entries(env["projects"], env["packs"], "packed")


def test_missing_pack_file_is_error(env):
    _write(env["projects"] / "packed" / "pose_pack.json", {"pack": "test_pack", "version": 9})
    with pytest.raises(PosePackError, match="팩 파일이 없습니다"):
        _load(env, "packed")


@pytest.mark.parametrize("pin", [{"pack": "Bad Name", "version": 1}, {"pack": "ok", "version": 0}, {"pack": "ok", "version": "1"},
                                 {"pack": "ok", "version": 1, "background_overrides": []}])
def test_invalid_pin_rejected(tmp_path, pin):
    _write(tmp_path / "w" / "pose_pack.json", pin)
    with pytest.raises(PosePackError):
        read_pack_pin(tmp_path, "w")


def test_no_roster_or_no_pin_means_legacy(tmp_path):
    assert read_pack_pin(tmp_path, None) is None
    assert read_pack_pin(tmp_path, "nothing") is None
