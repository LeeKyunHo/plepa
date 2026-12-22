"""
tests/test_outfit_references.py
의상별 레퍼런스 선택, 레퍼런스 생성 도구 검증. 새 작품·의상이 늘어나도 고칠 필요가 없도록 임시 작품을 씁니다.
"""

from __future__ import annotations

import json
from types import SimpleNamespace

from PIL import Image
import pytest

from plepa_engine.models import PoseEntry
from plepa_engine.services.generation import outfit_refs
from scripts import make_references


@pytest.fixture
def work(tmp_path):
    root = tmp_path / "w"
    (root / "characters").mkdir(parents=True)
    (root / "references").mkdir()
    (root / "pose_pack.json").write_text("{}", encoding="utf-8")
    (root / "characters" / "aa.json").write_text(
        json.dumps({"prefix": "aa", "outfits": {"cover": "coat", "field": "suit"}}), encoding="utf-8")
    return root


def _pose(slot, prompt="standing"):
    return PoseEntry(code="001", label="x", section="pack", prompt=prompt, required_outfit=slot)


def _resolve(work, pose, client=None, **over):
    params = SimpleNamespace(**{**dict(no_ref=False, ref_image=None, dry_run=client is None, mock=False, censor_only=False), **over})
    plan = SimpleNamespace(uploaded_refs={}, client=client)
    char = SimpleNamespace(prefix="aa")
    return [outfit_refs.resolve_outfit_reference(char, pose, "w", plan, params, 0.45, work.parent) for _ in range(2)]


def test_pose_uses_the_reference_of_its_own_outfit_only(work):
    (work / "references" / "aa_cover.webp").write_bytes(b"x")
    assert _resolve(work, _pose("cover"))[0] == "aa_cover.webp"
    assert _resolve(work, _pose("field"))[0] is None
    assert _resolve(work, _pose("nude"))[0] is None
    assert _resolve(work, _pose("cover"), no_ref=True)[0] is None


def test_reference_is_uploaded_once_and_failure_does_not_stop_the_batch(work):
    (work / "references" / "aa_cover.webp").write_bytes(b"x")
    calls = []

    def upload(path, fail=False):
        calls.append(path)
        if fail:
            raise OSError("연결 끊김")
        return "server.webp"

    assert _resolve(work, _pose("cover"), SimpleNamespace(upload_image=upload)) == ["server.webp"] * 2
    assert len(calls) == 1
    failing = SimpleNamespace(upload_image=lambda p: upload(p, fail=True))
    assert _resolve(work, _pose("cover"), failing) == [None, None]


def test_reference_background_loses_its_colour_cast(tmp_path):
    path = tmp_path / "r.webp"
    Image.new("RGB", (80, 80), (180, 200, 190)).save(path, "WEBP", lossless=True)
    make_references.neutralize_background(path)
    with Image.open(path) as im:
        pixel = im.convert("RGB").getpixel((40, 40))
    assert max(pixel) - min(pixel) <= 3


def test_reference_prompt_drops_body_emphasis_but_keeps_the_rest():
    text = "1boy, (subtle small bulge under clothing:1.15), (black hair:1.1)"
    assert make_references._BODY_EMPHASIS_RE.sub("", text) == "1boy, (black hair:1.1)"
