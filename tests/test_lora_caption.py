"""오프라인 단위 테스트: scripts/lora_tools/caption_rules.py."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

from lora_tools.caption_rules import (  # noqa: E402
    detect_outfit_concentration,
    load_character_config,
    separate_caption,
)


def _sample_cfg() -> dict:
    return {
        "name": "test_oc",
        "trigger_token": "test_oc_v1",
        "identity_tags_to_strip": ["brown_hair", "long_hair", "amber_eyes", "hair_ribbon"],
        "always_keep_tags": ["1girl", "solo"],
        "drop_quality_tags": ["masterpiece", "best_quality"],
        "state_preserve_tags": ["wet_hair"],
        "outfit_tags_to_watch": ["maid"],
    }


def test_separate_caption_filters_non_general_and_separates_identity():
    cfg = _sample_cfg()
    raw = {
        "1girl": 0.99,
        "solo": 0.98,
        "brown hair": 0.95,
        "amber_eyes": 0.92,
        "wet_hair": 0.70,
        "masterpiece": 0.90,
        "maid": 0.88,
        "white_shirt": 0.75,
        "ponytail": 0.60,
        "sensitive": 0.85,  # rating tag (non-general)
        "some_ip_char": 0.80,  # character tag (non-general)
    }
    general = {"1girl", "solo", "brown_hair", "amber_eyes", "wet_hair", "masterpiece", "maid", "white_shirt", "ponytail"}
    res = separate_caption(raw, cfg, threshold=0.35, general_tags=general)

    assert res["caption"].startswith("test_oc_v1, ")
    assert "brown_hair" not in res["kept_tags"]
    assert "amber_eyes" not in res["kept_tags"]
    assert "masterpiece" not in res["kept_tags"]
    assert "wet_hair" in res["kept_tags"]
    assert "maid" in res["kept_tags"]
    assert "white_shirt" in res["kept_tags"]
    assert set(res["filtered_non_general"]) == {"sensitive", "some_ip_char"}
    assert "ponytail" in res["appearance_warnings"]


def test_separate_caption_keeps_required_always_keep_tags():
    cfg = _sample_cfg()
    res = separate_caption({"maid": 0.9}, cfg, threshold=0.35, general_tags={"maid"})
    assert "1girl" in res["kept_tags"]
    assert "solo" in res["kept_tags"]
    assert res["caption"].startswith("test_oc_v1, ")


def test_detect_outfit_concentration_warns_above_40_percent():
    captions = [
        ["1girl", "maid", "smile"],
        ["1girl", "maid", "standing"],
        ["1girl", "maid", "sitting"],
        ["1girl", "bikini", "beach"],
        ["1girl", "kimono", "festival"],
    ]
    warns = detect_outfit_concentration(captions, watch_tags=["maid"], threshold=0.40)
    assert len(warns) == 1
    assert "maid" in warns[0]
    assert "60.0%" in warns[0]


def test_load_character_config_validates_schema(tmp_path: Path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"name": "x"}), encoding="utf-8")
    with pytest.raises(ValueError):
        load_character_config(bad)

    bad_tok = tmp_path / "bad_tok.json"
    cfg = _sample_cfg()
    cfg["trigger_token"] = "bad token!!"
    bad_tok.write_text(json.dumps(cfg), encoding="utf-8")
    with pytest.raises(ValueError):
        load_character_config(bad_tok)
