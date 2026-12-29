"""비교 시험 도구: 한 가지만 바뀌는지, 헛시험을 알려 주는지 확인합니다."""

import json
from types import SimpleNamespace

import pytest
from PIL import Image

from plepa_engine import anima
from plepa_engine import anima_compare as ac
from plepa_engine.anima_pairs import PairGuides

TRIAL = {"question": "q", "suspect": "s", "jobs": [{"char": "kar", "pose": "P01"}], "seeds": [1, 2],
         "variants": {"a": {"replace": {"black trousers": "long trousers"}}}}


def _write(tmp_path, **change):
    path = tmp_path / "t.json"
    path.write_text(json.dumps({**TRIAL, **change}, ensure_ascii=False), encoding="utf-8")
    return path


def test_load_trial_rejects_incomplete_or_unknown(tmp_path):
    assert ac.load_trial(_write(tmp_path))["seeds"] == [1, 2]
    for bad in ({"suspect": ""}, {"variants": {"a": {}}}, {"variants": {"a": {"prompt": "x"}}}, {"variants": {"기준": {"add": "x"}}}):
        with pytest.raises(ValueError):
            ac.load_trial(_write(tmp_path, **bad))


def test_change_reaches_every_region_and_is_undone(monkeypatch):
    seen = {}

    def fake(plan, params, loras, positive, negative, *args, **kwargs):
        seen.update(positive=positive, negative=negative, guides=kwargs["guides"])
        return {}

    monkeypatch.setattr(anima, "build_item_workflow", fake)
    used = set()
    guides = PairGuides(regions=(("1girl, black trousers", "m1"), ("1boy", "m2")), depth=None)
    with ac._changed({"replace": {"black trousers": "long trousers", "hat": "cap"}, "add": "night", "add_negative": "shorts"}, used):
        anima.build_item_workflow(None, None, [], "dance", "bad", guides=guides)
    assert seen["positive"] == "dance, night" and seen["negative"] == "bad, shorts"
    assert seen["guides"].regions == (("1girl, long trousers", "m1"), ("1boy", "m2"))
    assert used == {"black trousers"} and anima.build_item_workflow is fake


def test_run_trial_pairs_seeds_and_reports_useless_change(monkeypatch, tmp_path):
    calls = []

    class Service:
        def __init__(self, **_):
            pass

        def run_batch(self, params, quiet):
            calls.append((params.seed, params.cfg, params.auto_qc))
            path = tmp_path / f"{len(calls)}.png"
            Image.new("RGB", (20, 30)).save(path)
            return [SimpleNamespace(success=True, image_path=path)]

    monkeypatch.setattr(ac, "GenerationService", Service)
    trial = {**TRIAL, "variants": {**TRIAL["variants"], "b": {"params": {"cfg": 3.0}}}}
    logs = []
    rows = ac.run_trial(trial, tmp_path, log=logs.append)
    assert calls == [(1, None, False), (2, None, False)] * 2 + [(1, 3.0, False), (2, 3.0, False)]
    assert any("바뀌지 않음" in line for line in logs)
    assert ac.write_sheet(rows, tmp_path).is_file()
    record = ac.write_record(trial, rows, tmp_path).read_text(encoding="utf-8")
    assert "의심한 원인:** s" in record and "적용 안 된 문구: black trousers" in record and "| 2 | b |" in record


def test_example_trial_is_valid():
    ac.load_trial(ac.Path(__file__).resolve().parents[1] / "data" / "anima_trials" / "example_closed_shirt.json")
