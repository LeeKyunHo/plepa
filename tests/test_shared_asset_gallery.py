"""캐릭터가 아닌 공용 에셋(NPC·몬스터·배경 등)이 갤러리 스캔에서 누락되지 않는지 검증합니다."""

from pathlib import Path

from plepa_engine.services.asset_helpers import scan_misc_assets_in_roster


def _touch(p: Path) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(b"x")


def _scan(tmp_path: Path) -> dict:
    return {a["name"]: a["type"] for a in scan_misc_assets_in_roster(tmp_path)}


def test_shared_folders_are_listed_even_with_pose_like_names(tmp_path):
    _touch(tmp_path / "characters" / "noa.json")
    _touch(tmp_path / "assets" / "v2_extra" / "npc" / "ele_001_기본.webp")
    _touch(tmp_path / "assets" / "v2_extra" / "mon" / "mon_f1_goblin.webp")
    _touch(tmp_path / "assets" / "npc" / "mar_001_기본.webp")
    _touch(tmp_path / "assets" / "props" / "key_01_gold.webp")

    assert _scan(tmp_path) == {
        "ele_001_기본.webp": "npc",
        "mon_f1_goblin.webp": "monster",
        "mar_001_기본.webp": "npc",
        "key_01_gold.webp": "props",
    }


def test_character_poses_origin_and_private_folders_stay_hidden(tmp_path):
    _touch(tmp_path / "characters" / "noa.json")
    _touch(tmp_path / "assets" / "noa" / "01_normal" / "noa_001_기본.webp")
    _touch(tmp_path / "assets" / "noa_origin" / "noa_301_x.webp")
    _touch(tmp_path / "assets" / "v2_extra" / "_legacy_unused" / "npc" / "ele_001_기본.webp")
    _touch(tmp_path / "assets" / "noa" / "sheet.png")

    assert _scan(tmp_path) == {"sheet.png": "sample"}
