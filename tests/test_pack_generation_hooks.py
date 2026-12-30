"""작품별 포즈 팩 3단계: 해상도·저장 폴더·배경 ID 훅 회귀 테스트 (임시 폴더의 가짜 팩 사용)."""

import pytest

from plepa_engine.pipeline.pack_rules import pack_background_text, pack_size, pack_subfolder
from plepa_engine.services.generation.plan import get_optimal_resolution_for_pose
from plepa_engine.services.generation.prepare import _resolve_3track_paths
from plepa_engine.services.pose_packs import build_pack_entries, validate_pack, PosePackError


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


# ── H13 저장 폴더 ──
def test_subfolder_follows_scene(db, tmp_path):
    assert pack_subfolder(db["080"]) == "01_normal"
    assert pack_subfolder(db["005"]) == "02_h_scenes"
    assert pack_subfolder(db["019"]) == "02_h_scenes"
    out, _legacy, sub_out, sub_origin = _resolve_3track_paths(
        tmp_path / "out", tmp_path / "origin", "tst", "080", "일상080", "hybrid", subfolder_override=pack_subfolder(db["080"])
    )
    assert sub_out.name == "01_normal" and out.parent.name == "01_normal" and sub_origin.name == "01_normal"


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
