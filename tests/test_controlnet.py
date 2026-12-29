"""ControlNet(OpenPose/Depth) 파이프라인 오프라인 회귀 테스트.

포즈·가이드 이미지는 테스트 안에서 임시로 만든다. 특정 포즈 코드·포즈 개수·캐릭터 이름에 기대지 않는다.
"""

from __future__ import annotations

import dataclasses
import json
import logging
from types import SimpleNamespace

import pytest

from batch_generator import create_parser
from plepa_engine import controlnet as cn
from plepa_engine.models import PoseEntry
from plepa_engine.services.generation.manifest import save_batch_manifest_atomic
from plepa_engine.services.generation_service import (
    GENERATION_OPTION_SPECS,
    GenerationParams,
    GenerationService,
)
from plepa_engine.services.schemas import PoseItemSchema
from plepa_engine.workflow_templates import build_sdxl_workflow

_CN_FIELDS = {"controlnet": True, "controlnet_model": None, "controlnet_strength_scale": 1.0}


class _FakeClient:
    def __init__(self, fail: bool = False):
        self.calls = []
        self.fail = fail

    def upload_image(self, path):
        self.calls.append(path.name)
        if self.fail:
            raise ConnectionError("offline")
        return f"remote_{path.name}"


def _pose(slots, code="T01"):
    return PoseEntry(code=code, section="poses", label="테스트", prompt="standing", controlnets=slots)


def _guide(tmp_path, name):
    p = tmp_path / name
    p.write_bytes(b"\x89PNG\r\n\x1a\n")
    return p


def _session(tmp_path, client=None, **kw):
    kw.setdefault("default_model", "cn_default.safetensors")
    return cn.ControlNetSession(client or _FakeClient(), base_dirs=(tmp_path,), quiet=True, **kw)


def _nodes(wf, cls):
    return [(nid, n) for nid, n in wf.items() if n.get("class_type") == cls]


def _build(controlnets=None):
    return build_sdxl_workflow("1girl", "lowres", "t", seed=7, controlnets=controlnets)


def _ksampler_inputs(wf):
    return _nodes(wf, "KSampler")[0][1]["inputs"]


# ① 노드 그래프: 단독 / 2중 체이닝 -------------------------------------------------

@pytest.mark.parametrize("kind", ["openpose", "depth"])
def test_single_slot_graph(tmp_path, kind):
    _guide(tmp_path, f"{kind}.png")
    resolved = _session(tmp_path).resolve(_pose([{"image": f"{kind}.png", "type": kind}]))
    wf = _build(resolved)
    applies = _nodes(wf, "ControlNetApplyAdvanced")
    assert len(applies) == 1 and len(_nodes(wf, "ControlNetLoader")) == 1
    apply_id, apply = applies[0]
    assert apply["inputs"]["strength"] == cn.DEFAULT_STRENGTH
    assert (apply["inputs"]["start_percent"], apply["inputs"]["end_percent"]) == (0.0, 0.65)
    assert "vae" in apply["inputs"]
    image_node = wf[apply["inputs"]["image"][0]]
    assert image_node["class_type"] == "LoadImage" and image_node["inputs"]["image"] == f"remote_{kind}.png"
    ks = _ksampler_inputs(wf)
    assert ks["positive"] == [apply_id, 0] and ks["negative"] == [apply_id, 1]
    assert not _nodes(wf, "SetUnionControlNetType")


def test_openpose_depth_chain_graph(tmp_path):
    _guide(tmp_path, "pose.png")
    _guide(tmp_path, "depth.png")
    slots = [
        {"image": "pose.png", "type": "openpose", "model": "op.safetensors", "strength": 0.8},
        {"image": "depth.png", "type": "depth", "model": "depth.safetensors", "end_percent": 0.5},
    ]
    wf = _build(_session(tmp_path).resolve(_pose(slots)))
    applies = _nodes(wf, "ControlNetApplyAdvanced")
    assert len(applies) == 2
    (first_id, first), (second_id, second) = applies
    text_ids = {nid for nid, _ in _nodes(wf, "CLIPTextEncode")}
    assert first["inputs"]["positive"][0] in text_ids
    assert second["inputs"]["positive"] == [first_id, 0] and second["inputs"]["negative"] == [first_id, 1]
    assert _ksampler_inputs(wf)["positive"] == [second_id, 0]
    loaders = sorted(n["inputs"]["control_net_name"] for _, n in _nodes(wf, "ControlNetLoader"))
    assert loaders == ["depth.safetensors", "op.safetensors"]
    assert first["inputs"]["strength"] == 0.8 and second["inputs"]["end_percent"] == 0.5
    # 얼굴 디테일러는 ControlNet을 거치지 않은 원래 프롬프트를 쓴다 (크롭 영역과 가이드 위치가 다르므로)
    fd = _nodes(wf, "FaceDetailer")[0][1]["inputs"]
    assert fd["positive"][0] in text_ids


def test_same_model_shares_one_loader(tmp_path):
    _guide(tmp_path, "a.png")
    _guide(tmp_path, "b.png")
    slots = [{"image": "a.png", "type": "openpose"}, {"image": "b.png", "type": "depth"}]
    wf = _build(_session(tmp_path).resolve(_pose(slots)))
    assert len(_nodes(wf, "ControlNetLoader")) == 1
    assert len(_nodes(wf, "ControlNetApplyAdvanced")) == 2


def test_no_controlnet_keeps_workflow_identical():
    assert _build(None) == _build([]) == build_sdxl_workflow("1girl", "lowres", "t", seed=7)
    classes = {n["class_type"] for n in _build(None).values()}
    assert not classes & {"ControlNetLoader", "ControlNetApplyAdvanced", "SetUnionControlNetType"}


# ② Union 모델 -----------------------------------------------------------------

def test_union_slots_insert_set_union_type(tmp_path):
    _guide(tmp_path, "pose.png")
    _guide(tmp_path, "depth.png")
    slots = [
        {"image": "pose.png", "type": "openpose", "is_union": True},
        {"image": "depth.png", "type": "depth", "is_union": True},
    ]
    wf = _build(_session(tmp_path, default_model="union.safetensors").resolve(_pose(slots)))
    unions = _nodes(wf, "SetUnionControlNetType")
    assert [n["inputs"]["type"] for _, n in unions] == ["openpose", "depth"]
    loader_id = _nodes(wf, "ControlNetLoader")[0][0]
    assert all(n["inputs"]["control_net"] == [loader_id, 0] for _, n in unions)
    applies = [n for _, n in _nodes(wf, "ControlNetApplyAdvanced")]
    assert [a["inputs"]["control_net"][0] for a in applies] == [uid for uid, _ in unions]


def test_union_type_mapping_and_unknown_type():
    spec = cn.ControlNetSpec(image="x.png", type="canny", is_union=True)
    values, _ = cn.validate_spec(spec, "m.safetensors")
    assert values["union_type"] == "canny/lineart/anime_lineart/mlsd"
    values, _ = cn.validate_spec(cn.ControlNetSpec(image="x.png", type="mystery"), "m.safetensors")
    assert values["union_type"] == "auto"


# ③ 안전 폴백 -------------------------------------------------------------------

def test_missing_guide_falls_back_with_warning(tmp_path, caplog):
    with caplog.at_level(logging.WARNING, logger="plepa_engine.controlnet"):
        resolved = _session(tmp_path).resolve(_pose([{"image": "nope.png", "type": "openpose"}]))
    assert resolved == []
    assert "nope.png" in caplog.text and "일반 생성" in caplog.text


def test_partial_failure_keeps_valid_slot(tmp_path):
    _guide(tmp_path, "pose.png")
    slots = [{"image": "pose.png", "type": "openpose"}, {"image": "gone.png", "type": "depth"}]
    resolved = _session(tmp_path).resolve(_pose(slots))
    assert [r.type for r in resolved] == ["openpose"]


@pytest.mark.parametrize("slot,needle", [
    ({"image": "g.png"}, "모델"),
    ({"image": "g.png", "model": "m", "start_percent": 0.7, "end_percent": 0.3}, "구간"),
    ({"image": "g.png", "model": "m", "strength": 9}, "strength"),
    ({"type": "depth", "model": "m"}, "image"),
])
def test_invalid_slot_is_dropped(tmp_path, caplog, slot, needle):
    _guide(tmp_path, "g.png")
    with caplog.at_level(logging.WARNING, logger="plepa_engine.controlnet"):
        resolved = _session(tmp_path, default_model=None).resolve(_pose([slot]))
    assert resolved == [] and needle in caplog.text


def test_upload_failure_and_disabled_option(tmp_path):
    _guide(tmp_path, "g.png")
    pose = _pose([{"image": "g.png"}])
    assert _session(tmp_path, client=_FakeClient(fail=True)).resolve(pose) == []
    assert _session(tmp_path, enabled=False).resolve(pose) == []
    assert _session(tmp_path).resolve(_pose(None)) == []
    assert cn.parse_controlnet_specs("bad")[0] == []


def test_strength_scale_applies_and_zero_skips(tmp_path):
    _guide(tmp_path, "g.png")
    pose = _pose([{"image": "g.png", "strength": 0.6}])
    assert _session(tmp_path, strength_scale=1.5).resolve(pose)[0].strength == pytest.approx(0.9)
    assert _session(tmp_path, strength_scale=0.0).resolve(pose) == []


# ④ 업로드 캐시 ----------------------------------------------------------------

def test_duplicate_uploads_are_cached(tmp_path):
    _guide(tmp_path, "shared.png")
    client = _FakeClient()
    session = _session(tmp_path, client=client)
    poses = [_pose([{"image": "shared.png"}], code=c) for c in ("A1", "A2", "A3")]
    assert session.prime(poses) == 1
    for p in poses:
        assert session.resolve(p)[0].image_name == "remote_shared.png"
    assert client.calls == ["shared.png"]


def test_failed_upload_is_not_retried(tmp_path):
    _guide(tmp_path, "g.png")
    client = _FakeClient(fail=True)
    session = _session(tmp_path, client=client)
    for code in ("B1", "B2"):
        session.resolve(_pose([{"image": "g.png"}], code=code))
    assert client.calls == ["g.png"]


def test_dry_run_and_mock_never_upload(tmp_path):
    _guide(tmp_path, "g.png")
    for flag in ("dry_run", "mock"):
        client = _FakeClient()
        params = GenerationParams(character_expr="x", engine="sdxl", controlnet_model="m.safetensors", **{flag: True})
        session = cn.ControlNetSession.from_params(params, client, quiet=True)
        session.base_dirs = (tmp_path,)
        assert session.resolve(_pose([{"image": "g.png"}]))[0].image_name == "g.png"
        assert client.calls == []


def test_attach_to_plan_primes_planned_poses(tmp_path):
    _guide(tmp_path, "g.png")
    client = _FakeClient()
    db = {"P1": _pose([{"image": str(tmp_path / "g.png")}], "P1"), "P2": _pose(None, "P2")}
    plan = SimpleNamespace(client=client, db=db, char_pose_map={"c": ["P1", "P2"]}, controlnet=None)
    params = GenerationParams(character_expr="x", engine="sdxl", controlnet_model="m.safetensors")
    cn.attach_to_plan(plan, params, quiet=True)
    assert client.calls == ["g.png"]
    assert cn.resolve_for_plan(plan, db["P1"])[0].model == "m.safetensors"
    assert cn.resolve_for_plan(SimpleNamespace(), db["P1"]) == []


# 데이터 모델 · 매니페스트 --------------------------------------------------------

def test_pose_entry_and_schema_carry_controlnets():
    slots = [{"image": "a.png", "type": "openpose"}]
    entry = PoseEntry.from_dict("T9", "poses", {"label": "x", "prompt": "p", "controlnets": slots})
    assert entry.controlnets == slots
    assert PoseEntry.from_dict("T9", "poses", {"label": "x", "prompt": "p"}).controlnets is None
    assert PoseItemSchema.from_pose_entry(entry).to_pose_entry("T9", "poses").controlnets == slots
    PoseItemSchema.model_validate({"label": "x", "controlnets": "malformed"})  # DB 로드를 막지 않는다


def test_manifest_records_applied_controlnets(tmp_path):
    _guide(tmp_path, "g.png")
    resolved = _session(tmp_path).resolve(_pose([{"image": "g.png", "type": "depth"}]))
    target = SimpleNamespace(code="T1", label="x", section="poses", output_filename="t.webp",
                             assembled_prompt="", seed=1, regen_round=0,
                             controlnets=[r.to_manifest() for r in resolved])
    result = SimpleNamespace(target=target, success=True, skipped=False, duration_sec=1.0,
                             error_message=None, qc_passed=True, qc_reason=None, qc_warnings=None, retries=0)
    save_batch_manifest_atomic(tmp_path, SimpleNamespace(prefix="p", name="n"), "r", SimpleNamespace(engine="sdxl"), [result])
    item = json.loads((tmp_path / "_batch_manifest.json").read_text(encoding="utf-8"))["items"][0]
    assert item["controlnets"] == [{"type": "depth", "model": "cn_default.safetensors", "image": "g.png",
                                    "strength": 0.65, "start_percent": 0.0, "end_percent": 0.65, "is_union": False}]


# ⑤ Trinity Sync --------------------------------------------------------------

def test_trinity_sync_specs_params_cli_gui():
    specs = {s["field"]: s for s in GENERATION_OPTION_SPECS}
    params = GenerationParams(character_expr="x", engine="sdxl")
    defaults = create_parser().parse_args([])
    for field, default in _CN_FIELDS.items():
        assert specs[field]["default"] == default
        assert getattr(params, field) == default
        assert getattr(defaults, field) == default
    args = create_parser().parse_args(
        ["--no-controlnet", "--controlnet-model", "u.safetensors", "--controlnet-strength-scale", "0.5"]
    )
    assert (args.controlnet, args.controlnet_model, args.controlnet_strength_scale) == (False, "u.safetensors", 0.5)
    from plepa_gui.components.option_controls import normalize_option_values

    gui = normalize_option_values(GENERATION_OPTION_SPECS, {"controlnet_strength_scale": "0.75"})
    assert gui["controlnet"] is True and gui["controlnet_model"] is None
    assert gui["controlnet_strength_scale"] == 0.75
    GenerationParams(character_expr="x", **gui)


def test_mock_batch_records_controlnet_end_to_end(tmp_path, monkeypatch):
    """임의 로스터·캐릭터·포즈 1개에 ControlNet을 붙여 mock 배치를 돌린다 (이름은 실행 시점에 고른다)."""
    svc = GenerationService()
    pick = None
    for roster in svc.char_svc.list_rosters():
        db = svc.pose_svc.load_pose_db(engine="sdxl", roster=roster)
        for char, _ in svc.char_svc.resolve_characters("all", roster):
            code = next((c for c, p in db.items()
                         if p.is_active and svc.pose_svc.is_pose_allowed_for_character(p, char, roster=roster, code=c)), None)
            if code:
                pick = (roster, char.prefix, code)
                break
        if pick:
            break
    if pick is None:
        pytest.skip("생성 가능한 로스터/캐릭터/포즈가 없음")
    roster, prefix, code = pick
    guide = _guide(tmp_path, "guide.png")
    original = svc.pose_svc.load_pose_db

    def patched(*a, **kw):
        db = original(*a, **kw)
        if code in db:
            db[code] = dataclasses.replace(db[code], controlnets=[
                {"image": str(guide), "type": "openpose"}, {"image": "missing.png", "type": "depth"},
            ])
        return db

    monkeypatch.setattr(svc.pose_svc, "load_pose_db", patched)
    out_root = tmp_path / "out"
    params = GenerationParams(character_expr=prefix, pose_expr=code, engine="sdxl", roster=roster, mock=True,
                              out_dir=str(out_root), controlnet_model="m.safetensors", auto_qc=False)
    res = svc.run_batch(params, quiet=True)
    assert len(res) == 1 and res[0].success
    assert [c["type"] for c in res[0].target.controlnets] == ["openpose"]
    manifest = next(out_root.rglob("_batch_manifest.json"))
    item = json.loads(manifest.read_text(encoding="utf-8"))["items"][0]
    assert item["controlnets"][0]["image"] == "guide.png"
