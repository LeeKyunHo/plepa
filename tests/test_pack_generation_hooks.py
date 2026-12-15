"""작품별 포즈 팩 3단계: 해상도·검열·체위 분류·앵커·저장 폴더·배경 ID 훅 회귀 테스트 (임시 폴더의 가짜 팩 사용)."""

import json
from pathlib import Path

import pytest

import plepa_engine.censor as censor_pkg
import plepa_engine.config as config
from plepa_engine.censor import get_pose_anchor_box, get_pose_category, is_pose_censor_required
from plepa_engine.censor.pack_policy import infer_pack_roster
from plepa_engine.pipeline.pack_rules import pack_background_text, pack_size, pack_subfolder
from plepa_engine.services.generation.plan import get_optimal_resolution_for_pose
from plepa_engine.services.generation.prepare import _resolve_3track_paths
from plepa_engine.services.pose_packs import build_pack_entries, validate_pack, PosePackError

ROSTER = "packwork"


def _item(**over):
    base = {
        "label": "인사", "prompt": "solo, waving", "outfit": "casual", "scene": "daily", "people": "solo",
        "background": "always", "background_id": "cafe", "orientation": "portrait", "censor": "none", "stability": "stable",
    }
    base.update(over)
    return base


# 번호만 보면 코어 규칙이 반대로 판정하는 코드로 구성(일상인데 080·150·209, 성인인데 005·019 등)
POSES = {
    "005": _item(label="성인", prompt="missionary, lying on back", scene="adult", outfit="nude", censor="required",
                 background="none", background_id=None, orientation="landscape"),
    "019": _item(label="자동", scene="romance", outfit="nude", censor="auto", background="none", background_id=None),
    "024": _item(label="뒷모습", orientation="landscape"),
    "037": _item(label="일상037"),
    "064": _item(label="착의자동", censor="auto"),
    "080": _item(label="일상080", prompt="doggystyle pose reference, standing"),
    "150": _item(label="일상150"),
    "209": _item(label="일상209", background_id="street"),
}
PACK = {
    "pack": "trap", "version": 1, "outfit_slots": ["casual"],
    "generation": {"portrait": [896, 1152], "landscape": [1152, 896]},
    "backgrounds": {"cafe": "cozy cafe interior", "street": "city street at dusk"},
    "poses": POSES,
}


@pytest.fixture
def db():
    validate_pack(PACK, "trap", 1)
    return build_pack_entries(PACK, "trap", 1, background_overrides={"street": "rainy city street at night", "moon": "x"})


@pytest.fixture
def pack_roster(tmp_path, monkeypatch, db):
    (tmp_path / ROSTER).mkdir()
    (tmp_path / ROSTER / "pose_pack.json").write_text(json.dumps({"pack": "trap", "version": 1}), encoding="utf-8")
    monkeypatch.setattr(config, "PROJECTS_DIR", tmp_path)
    monkeypatch.setattr(censor_pkg, "_get_cached_pose_db", lambda roster=None: db if roster == ROSTER else {}, raising=False)
    return tmp_path


# ── H10 해상도 ──
def test_orientation_uses_pack_generation_sizes(db):
    assert get_optimal_resolution_for_pose(db["080"], 832, 1216) == (896, 1152)
    assert get_optimal_resolution_for_pose(db["024"], 832, 1216) == (1152, 896)
    assert get_optimal_resolution_for_pose(db["005"], 1216, 832) == (1152, 896)


def test_user_specified_size_still_wins(db):
    assert get_optimal_resolution_for_pose(db["080"], 1000, 700, user_specified=True) == (1000, 700)


def test_orientation_without_generation_block_swaps_default(db):
    pack = dict(PACK, generation=None)
    entries = build_pack_entries(pack, "trap", 1)
    assert pack_size(entries["024"], 832, 1216) == (1216, 832)
    assert pack_size(entries["037"], 1216, 832) == (832, 1216)


@pytest.mark.parametrize("gen", [{"portrait": [1216, 832]}, {"landscape": [832]}, {"portrait": ["832", 1216]}, []])
def test_invalid_generation_block_rejected(gen):
    with pytest.raises(PosePackError, match="generation"):
        validate_pack(dict(PACK, generation=gen), "trap", 1)


# ── H11 검열 의무·체위 분류·앵커 ──
@pytest.mark.parametrize("code,nude,expected", [
    ("005", False, True),   # required
    ("019", False, True),   # auto + 누드 칸
    ("064", False, False),  # auto + 착의 칸
    ("064", True, True),    # auto + 호출자가 누드라고 알림
    ("037", True, False),   # none (코어였다면 037은 검열 대상)
    ("080", False, False),  # none (코어였다면 080~139는 검열 대상)
    ("150", False, False),  # none (코어였다면 오토코노코 대역)
])
def test_censor_follows_pack_field_with_pose(pack_roster, db, code, nude, expected):
    assert is_pose_censor_required(pose_code=code, pose=db[code], is_nude=nude, roster=ROSTER) is expected
    assert is_pose_censor_required(pose_code=code, is_nude=nude, roster=ROSTER) is expected


def test_censor_from_file_name_ignores_folder_exemption(pack_roster):
    exempt_folder = f"C:/x/projects/{ROSTER}/assets/tst/01_emotions/tst_005_성인.webp"
    assert is_pose_censor_required(file_path=exempt_folder, roster=ROSTER) is True
    h_folder = f"C:/x/projects/{ROSTER}/assets/tst/02_h_scenes/tst_080_일상080.webp"
    assert is_pose_censor_required(file_path=h_folder, roster=ROSTER) is False


def test_unknown_code_in_pack_roster_is_censored_conservatively(pack_roster):
    assert is_pose_censor_required(pose_code="999", roster=ROSTER) is True


def test_category_and_anchor_follow_scene(pack_roster):
    assert get_pose_category("005", roster=ROSTER) == "missionary"
    assert get_pose_category("080", roster=ROSTER) is None, "일상 팩 포즈는 체위 분류 대상이 아님"
    assert get_pose_anchor_box("080", 1000, 1000, roster=ROSTER) is None
    assert get_pose_anchor_box("005", 1000, 1000, roster=ROSTER) is not None


# ── H12 폴더 일괄 검열 시 작품 추론 ──
def test_infer_pack_roster_only_for_pack_works(pack_roster):
    (pack_roster / "plainwork").mkdir()
    assert infer_pack_roster(f"C:/x/projects/{ROSTER}/assets/tst/01_normal/tst_080_a.webp") == ROSTER
    assert infer_pack_roster("C:/x/projects/plainwork/assets/tst/01_normal/tst_080_a.webp") is None
    assert infer_pack_roster("C:/x/elsewhere/tst_080_a.webp") is None


def test_batch_censor_passes_pack_roster(pack_roster, monkeypatch):
    folder = pack_roster / ROSTER / "assets" / "tst" / "02_h_scenes"
    folder.mkdir(parents=True)
    (folder / "tst_080_일상080.webp").write_bytes(b"x")
    (folder / "tst_005_성인.webp").write_bytes(b"x")
    seen = []
    monkeypatch.setattr(censor_pkg, "censor_file", lambda **kw: seen.append((Path(kw["src_path"]).name, kw.get("roster"))) or None, raising=False)
    censor_pkg.run_batch_censor(folder)
    assert seen == [("tst_005_성인.webp", ROSTER)], "일상 080은 건너뛰고 성인 005만 작품 정보와 함께 검열"


# ── H13 저장 폴더 ──
def test_subfolder_follows_scene(db, tmp_path):
    assert pack_subfolder(db["080"]) == "01_normal"
    assert pack_subfolder(db["005"]) == "02_h_scenes"
    assert pack_subfolder(db["019"]) == "02_h_scenes"
    out, _legacy, sub_out, _sub_origin, legacy_origin = _resolve_3track_paths(
        tmp_path / "out", tmp_path / "origin", "tst", "080", "일상080", "hybrid", subfolder_override=pack_subfolder(db["080"])
    )
    assert sub_out.name == "01_normal" and out.parent.name == "01_normal" and legacy_origin.name == "01_normal"


# ── 배경 ID ──
def test_background_text_and_overrides(db):
    assert pack_background_text(db["037"]) == "cozy cafe interior"
    assert pack_background_text(db["209"]) == "rainy city street at night", "작품 background_overrides 반영"
    assert db["209"].flags["pack"]["background_overridden"] is True
    assert db["037"].flags["pack"]["background_overridden"] is False
    assert pack_background_text(db["005"]) == ""


def test_core_pose_helpers_return_none():
    from plepa_engine.models import PoseEntry

    core = PoseEntry(code="080", section="h_scenes", label="x", prompt="x")
    assert pack_background_text(core) is None and pack_subfolder(core) is None and pack_size(core, 832, 1216) is None
