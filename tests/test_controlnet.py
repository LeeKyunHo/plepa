"""다인 포즈의 깊이 가이드: 기록 형식, 포즈 자료의 칸, 생성 옵션이 서로 맞는지 확인합니다."""

from __future__ import annotations

import dataclasses
import json
from types import SimpleNamespace

from batch_generator import create_parser
from plepa_engine.controlnet import ResolvedControlNet, describe
from plepa_engine.models import PoseEntry
from plepa_engine.services.generation.manifest import save_batch_manifest_atomic
from plepa_engine.services.generation_service import GENERATION_OPTION_SPECS, GenerationParams
from plepa_engine.services.schemas import PoseItemSchema

_FIELDS = {"controlnet": True, "controlnet_strength_scale": 1.0}


def _guide(**over):
    base = dict(type="depth", image_name="remote_g.png", model="lllite.safetensors", is_union=False, union_type="depth",
                strength=1.0, start_percent=0.0, end_percent=0.6, source="C:/x/g.png")
    return ResolvedControlNet(**{**base, **over})


def test_pose_entry_and_schema_carry_controlnets():
    slots = [{"image": "a.png", "type": "openpose"}]
    entry = PoseEntry.from_dict("T9", "poses", {"label": "x", "prompt": "p", "controlnets": slots})
    assert entry.controlnets == slots
    assert PoseEntry.from_dict("T9", "poses", {"label": "x", "prompt": "p"}).controlnets is None
    assert PoseItemSchema.from_pose_entry(entry).to_pose_entry("T9", "poses").controlnets == slots
    PoseItemSchema.model_validate({"label": "x", "controlnets": "malformed"})  # DB 로드를 막지 않는다


def test_manifest_records_used_guide(tmp_path):
    target = SimpleNamespace(code="T1", label="x", section="poses", output_filename="t.webp",
                             assembled_prompt="", seed=1, regen_round=0, controlnets=[_guide().to_manifest()])
    result = SimpleNamespace(target=target, success=True, skipped=False, duration_sec=1.0,
                             error_message=None, qc_passed=True, qc_reason=None, qc_warnings=None, retries=0)
    save_batch_manifest_atomic(tmp_path, SimpleNamespace(prefix="p", name="n"), "r", SimpleNamespace(engine="anima"), [result])
    item = json.loads((tmp_path / "_batch_manifest.json").read_text(encoding="utf-8"))["items"][0]
    assert item["controlnets"] == [{"type": "depth", "model": "lllite.safetensors", "image": "g.png",
                                    "strength": 1.0, "start_percent": 0.0, "end_percent": 0.6, "is_union": False}]


def test_progress_text_names_the_guides():
    assert describe([_guide(), _guide(type="openpose")]) == " [CN: depth+openpose]"
    assert describe([]) == ""


def test_options_match_params_and_cli():
    specs = {s["field"]: s["default"] for s in GENERATION_OPTION_SPECS if s["field"].startswith("controlnet")}
    params = {f.name: f.default for f in dataclasses.fields(GenerationParams) if f.name.startswith("controlnet")}
    args = create_parser().parse_args([])
    assert specs == params == _FIELDS
    assert {name: getattr(args, name) for name in _FIELDS} == _FIELDS
    assert create_parser().parse_args(["--no-controlnet"]).controlnet is False
