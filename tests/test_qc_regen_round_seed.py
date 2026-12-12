"""
tests/test_qc_regen_round_seed.py
QC 불량 재생성 회차(regen_round) 기반 시드 대역 분리 회귀 테스트:
같은 결정론적 시드로 재실행해도 이전 회차에서 실패한 시드 순서를 반복하지 않는지 검증합니다.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

from plepa_engine.services.generation.manifest import load_manifest_regen_rounds
from plepa_engine.services.generation.plan import compute_deterministic_pose_seed
from plepa_engine.services.generation.qc_attempts import (
    derive_retry_seed,
    derive_round_seed,
    resolve_regen_round,
)
from plepa_engine.services.generation_service import GenerationParams, default_generation_service


def test_round_seed_bands_do_not_overlap():
    base = 4242
    round0 = {derive_retry_seed(derive_round_seed(base, 0), a) for a in range(10)}
    round1 = {derive_retry_seed(derive_round_seed(base, 1), a) for a in range(10)}
    round2 = {derive_retry_seed(derive_round_seed(base, 2), a) for a in range(10)}
    assert derive_round_seed(base, 0) == base
    assert not (round0 & round1) and not (round1 & round2) and not (round0 & round2)
    assert derive_round_seed(base, 1) == derive_round_seed(base, 1)


def test_resolve_regen_round_increments_only_for_prev_qc_failure():
    params = SimpleNamespace(retry_qc_failed=True)
    assert resolve_regen_round("000", {}, set(), params) == 0
    assert resolve_regen_round("000", {"000": 2}, set(), params) == 2
    assert resolve_regen_round("000", {"000": 2}, {"000"}, params) == 3
    assert resolve_regen_round("000", {}, {"000"}, SimpleNamespace(retry_qc_failed=False)) == 0


def _manifest(out_root: Path) -> Path:
    found = list(out_root.rglob("_batch_manifest.json"))
    assert len(found) == 1
    return found[0]


def _item(manifest: Path, code: str) -> dict:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    return next(i for i in data["items"] if str(i["code"]) == code)


def _mark_qc_failed(manifest: Path, code: str) -> None:
    data = json.loads(manifest.read_text(encoding="utf-8"))
    for itm in data["items"]:
        if str(itm["code"]) == code:
            itm["qc_passed"] = False
            itm["qc_reason"] = "1인 씬 인원 초과 감지 (인원: 2명)"
    manifest.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def test_qc_failed_regeneration_moves_to_new_seed_band(tmp_path):
    out_root = tmp_path / "out"

    def _run():
        params = GenerationParams(
            character_expr="aya", pose_expr="000", roster="campus", mock=True,
            deterministic_pose_seed=True, out_dir=str(out_root),
        )
        res = default_generation_service.run_batch(params, quiet=True)
        assert len(res) == 1 and res[0].success
        return res[0]

    base = compute_deterministic_pose_seed("000", "aya")

    first = _run()
    manifest = _manifest(out_root)
    assert first.target.seed == base and _item(manifest, "000")["regen_round"] == 0

    _mark_qc_failed(manifest, "000")
    second = _run()
    assert second.target.regen_round == 1
    assert second.target.seed == derive_round_seed(base, 1) != base
    assert _item(manifest, "000")["regen_round"] == 1
    assert load_manifest_regen_rounds(manifest.parent) == {"000": 1}

    _mark_qc_failed(manifest, "000")
    third = _run()
    assert third.target.seed == derive_round_seed(base, 2)
    assert third.target.seed not in (first.target.seed, second.target.seed)

    # QC 통과 상태의 기존 파일은 보존되며 회차·시드 대역도 유지됩니다.
    kept = _run()
    assert kept.target.regen_round == 2 and kept.target.seed == derive_round_seed(base, 2)
    assert _item(manifest, "000")["regen_round"] == 2


def test_explicit_seed_is_not_salted(tmp_path):
    out_root = tmp_path / "out"
    params = GenerationParams(
        character_expr="aya", pose_expr="000", roster="campus", mock=True,
        seed=777, out_dir=str(out_root),
    )
    default_generation_service.run_batch(params, quiet=True)
    _mark_qc_failed(_manifest(out_root), "000")
    res = default_generation_service.run_batch(params, quiet=True)
    assert res[0].target.seed == 777 and res[0].target.regen_round == 1
