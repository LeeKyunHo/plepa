"""팩 작품의 2~3인 포즈 다시 뽑기, 상대 유지, 갤러리 이름·검색, 누락 계산, 보관 폴더 제외, 검열 기본값 (가짜 임시 폴더만 사용)."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
import pytest

from plepa_engine.anima_pairs import load_pair_entries, pair_file_label, resolve_cast, resolve_co_chars
from plepa_engine.services import asset_service as asset_mod
from plepa_engine.services import character_service as char_mod
from plepa_engine.services.asset_helpers import scan_character_assets, scan_character_variant_groups, scan_misc_assets_in_roster
from plepa_engine.services.asset_scope import co_char_from_file_name, pair_reroll_cast
from plepa_engine.services.batch_estimate import estimate_batch, partner_notice
from plepa_engine.services.generation.prepare import build_pose_work_item  # noqa: F401 - 가져오기 순환 확인
from plepa_engine.services.generation_service import GenerationParams, GenerationService
from plepa_engine.services.pose_service import default_pose_service as ps
from plepa_gui import api_file_ops
from plepa_gui.api_schemas import FillMissingRequest, RerollRequest
from plepa_gui.pages import mobile_viewer, pair_pose_picker
from plepa_gui.pages.gallery_parts import cache, filter_logic, lightbox_actions

PACK_ROSTER, CORE_ROSTER = "packwork", "corework"
PLAIN = "손잡고_걷기"


def _pose(label: str) -> dict:
    return {
        "label": label, "prompt": "solo, waving", "outfit": "default", "scene": "daily", "people": "solo",
        "background": "none", "orientation": "portrait", "censor": "none", "stability": "stable",
    }


def _char(prefix: str, gender: str) -> dict:
    return {
        "prefix": prefix, "name": prefix, "gender": gender, "sdxl_positive": "black hair, white shirt",
        "appearance": {"face_and_hair": "black hair", "physique": "slim", "outfit": "white shirt, long skirt"},
    }


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    return path


@pytest.fixture
def projects(tmp_path, monkeypatch):
    import plepa_engine.config as config

    root, packs = tmp_path / "projects", tmp_path / "data" / "pose_packs"
    packs.joinpath("fake").mkdir(parents=True)
    pack = {"pack": "fake", "version": 1, "poses": {"001": _pose("인사"), "002": _pose("미소")}}
    packs.joinpath("fake", "v1.json").write_text(json.dumps(pack, ensure_ascii=False), encoding="utf-8")
    for roster in (PACK_ROSTER, CORE_ROSTER):
        folder = root / roster / "characters"
        folder.mkdir(parents=True)
        for prefix, gender in (("hru", "female"), ("mna", "female"), ("oto", "otokonoko")):
            folder.joinpath(f"{prefix}.json").write_text(json.dumps(_char(prefix, gender)), encoding="utf-8")
    root.joinpath(PACK_ROSTER, "pose_pack.json").write_text('{"pack": "fake", "version": 1}', encoding="utf-8")
    import sys

    for name, module in list(sys.modules.items()):
        if name.startswith(("plepa_engine", "plepa_gui")) and hasattr(module, "PROJECTS_DIR"):
            monkeypatch.setattr(module, "PROJECTS_DIR", root)
    real = ps.load_pose_db.__func__
    from plepa_engine.services.pose_packs import build_pack_entries

    entries = build_pack_entries(pack, "fake", 1)

    def load(engine="sdxl", path=None, roster=None):
        if roster != PACK_ROSTER:
            return real(ps, engine=engine, path=path, roster=None)
        return {**entries, **(load_pair_entries() if engine == "anima" else {})}

    monkeypatch.setattr(ps, "load_pose_db", load)
    cache.invalidate_roster_cache()
    yield root
    cache.invalidate_roster_cache()


def _run(projects, **kw):
    return GenerationService().run_batch(GenerationParams(dry_run=True, auto_qc=False, **kw), quiet=True)


# ── 1) 팩 작품의 2~3인 포즈 ──
@pytest.mark.works
def test_real_loader_adds_only_pairs_to_pack():
    db = ps.load_pose_db(engine="anima", roster="trio_love")
    assert "P05" in db and "U01" not in db
    for expr in ("all", "001..999"):
        codes = ps.resolve_pose_codes(expr, db, roster="trio_love")
        assert codes and all(c.isdigit() for c in codes)
    assert ps.resolve_pose_codes("p5,001", db, roster="trio_love") == ["P05", "001"]
    with pytest.raises(ValueError):
        ps.resolve_pose_codes("U01", db, roster="trio_love")


def test_pack_reroll_replaces_original_file(projects):
    original = _touch(projects / PACK_ROSTER / "assets/hru/03_pairs" / f"hru_P05_{PLAIN}.webp")
    assert _run(projects, character_expr="hru", pose_expr="P05", roster=PACK_ROSTER, overwrite=True)[0].image_path == original
    other = _run(projects, character_expr="hru", pose_expr="P05", roster=PACK_ROSTER, co_char="mna", overwrite=True)[0].image_path
    assert other == original.with_name(f"hru_P05_{PLAIN}_with_mna.webp")


def test_reroll_ignores_punctuation_missing_from_stored_name(projects):
    original = _touch(projects / PACK_ROSTER / "assets/hru/03_pairs/hru_P02_공주님_안기_다른_구도.webp")
    assert "," in load_pair_entries()["P02"].label
    _touch(original.with_name("hru_P02_공주님_안기_다른_구도_4k.webp"))
    assert _run(projects, character_expr="hru", pose_expr="P02", roster=PACK_ROSTER, overwrite=True)[0].image_path == original


def test_core_roster_keeps_its_folder(projects):
    path = _run(projects, character_expr="hru", pose_expr="P05", roster=CORE_ROSTER)[0].image_path
    assert path.parent.name == "01_normal" and path.name == f"hru_P05_{PLAIN}_with_mob.webp"


# ── 2) 상대 캐릭터 유지 ──
@pytest.mark.parametrize("name, want", [
    (f"hru_P05_{PLAIN}.webp", None),
    (f"hru_P05_{PLAIN}_with_mob.webp", "mob"),
    (f"hru_P14_{PLAIN}_with_mob_ykn_1st.webp", "mob,ykn_1st"),
    (f"hru_P05_{PLAIN}_with_mna_4k.webp", "mna"),
])
def test_partner_is_read_from_file_name(name, want):
    assert co_char_from_file_name(name, ["hru", "mna", "ykn", "ykn_1st"]) == want


def test_reroll_keeps_the_same_file_name_for_every_pair_pose(projects):
    svc = char_mod.default_character_service
    people = {c.prefix: c for _, c, _ in svc.list_characters(roster=CORE_ROSTER)}
    checked = 0
    for code, pose in load_pair_entries().items():
        for prefix, char in people.items():
            for expr in ("", "mna", "oto", "mob,mna", "oto,mna", "hru,oto"):
                cast, _ = resolve_cast(char, resolve_co_chars(expr, svc, CORE_ROSTER), pose)
                if cast is None:
                    continue
                label = pair_file_label(char, cast, pose)
                co_char, blocked = pair_reroll_cast(CORE_ROSTER, prefix, code, f"{prefix}_{code}_{label.replace(' ', '_')}.webp", svc)
                again, _ = resolve_cast(char, resolve_co_chars(co_char, svc, CORE_ROSTER), pose)
                assert not blocked and pair_file_label(char, again, pose) == label, (code, prefix, expr)
                checked += 1
    assert checked > 100


def test_mobile_reroll_passes_partner_and_rejects_archives(projects):
    jobs = []
    manager = SimpleNamespace(enqueue_job=lambda params, label="": (jobs.append(params) or True, 1))
    conf = SimpleNamespace(get_config=lambda: {})

    def send(**kw):
        return api_file_ops.enqueue_reroll_job(RerollRequest(char="hru", roster=CORE_ROSTER, **kw), CORE_ROSTER, conf, manager)

    send(code="P05", rel_path=f"{CORE_ROSTER}/assets/hru/01_normal/hru_P05_{PLAIN}_with_mna.webp")
    assert jobs[-1].co_char == "mna" and jobs[-1].censor is False
    for bad in (f"{CORE_ROSTER}/assets/_legacy/2027-01-01/hru/hru_001.webp", f"{CORE_ROSTER}/assets/hru_origin/hru_001.webp",
                f"{CORE_ROSTER}/assets/hru/_legacy/hru_001.webp", f"{CORE_ROSTER}/assets/hru/../mna/mna_001.webp"):
        with pytest.raises(HTTPException):
            send(code="001", rel_path=bad)
    with pytest.raises(HTTPException) as err:
        send(code="P14", rel_path=f"{CORE_ROSTER}/assets/hru/01_normal/hru_P14.webp")
    assert "상대 캐릭터를 입력하세요" in err.value.detail
    assert len(jobs) == 1


def _lightbox(monkeypatch, path: Path, code: str):
    jobs, notes = [], []

    def enqueue(params, label="", on_complete=None):
        jobs.append(params)
        on_complete([], "stop")
        return True, 1

    monkeypatch.setattr(lightbox_actions.global_job_manager, "enqueue_job", enqueue)
    monkeypatch.setattr(lightbox_actions.ui, "notify", lambda msg, **k: notes.append(msg))

    async def direct(fn, *a, **k):
        return fn(*a, **k)

    monkeypatch.setattr(lightbox_actions.run, "io_bound", direct)
    ctx = {"state": {"roster": CORE_ROSTER}, "sync_queue_panel": lambda *_: None}
    asyncio.run(lightbox_actions.enqueue_lightbox_reroll("hru", code, False, path, ctx))
    return jobs, notes


def test_gallery_reroll_passes_partner_uncensored(projects, monkeypatch):
    base = projects / CORE_ROSTER / "assets"
    jobs, _ = _lightbox(monkeypatch, base / "hru/01_normal" / f"hru_P05_{PLAIN}_with_mna.webp", "P05")
    assert jobs[0].co_char == "mna" and jobs[0].censor is False
    jobs, notes = _lightbox(monkeypatch, base / "_legacy/2027-01-01/hru/hru_001_인사.webp", "001")
    assert not jobs and "보관 폴더" in notes[0]


# ── 3) 이름 표시와 검색 ──
def test_gallery_reads_numbered_anima_and_pack_labels(projects):
    for roster in (PACK_ROSTER, CORE_ROSTER):
        for name in ("hru_001_인사.webp", f"hru_P05_{PLAIN}.webp", "hru_U01_이름.webp"):
            _touch(projects / roster / "assets/hru/01_normal" / name)
        snap = cache.get_cached_roster_snapshot(roster, force_refresh=True)
        state = {"status_filter": "generated", "search_query": "손잡고"}
        assert filter_logic.filter_matrix_pose_codes(state, snap, snap["all_poses"]) == ["P05"]
        assert snap["all_poses"]["U01"].label
        chips = {key for key, _, _ in filter_logic.get_available_section_chips(snap["existing_codes"], snap["all_poses"])}
        assert {"pairs", "general"} <= chips
    assert cache.get_cached_roster_snapshot(PACK_ROSTER)["all_poses"]["001"].label == "인사"
    assert "U02" not in cache.get_cached_roster_snapshot(PACK_ROSTER)["all_poses"]
    assert len(cache.get_cached_roster_snapshot(CORE_ROSTER)["all_poses"]) > 600


def test_missing_view_is_not_flooded_by_anima_poses(projects):
    snap = cache.get_cached_roster_snapshot(CORE_ROSTER, force_refresh=True)
    codes = filter_logic.filter_matrix_pose_codes({"status_filter": "missing"}, snap, snap["all_poses"])
    assert codes and not any(c[0] in "PU" for c in codes)


# ── 4) 누락 계산 ──
def test_pack_missing_uses_pack_and_confirmed_pairs(projects):
    assets = projects / PACK_ROSTER / "assets"
    _touch(assets / "hru/01_normal/hru_001_인사.webp")
    _touch(assets / f"hru/03_pairs/hru_P05_{PLAIN}.webp")
    _touch(assets / "hru/03_pairs/hru_P01_공주님_안기.webp")  # 확인이 덜 된 포즈는 세지 않는다
    svc = asset_mod.default_asset_service
    want = {"hru": ["002"], "mna": ["001", "002", "P05"], "oto": ["001", "002", "P05"]}
    assert svc.get_missing_poses_by_character(PACK_ROSTER) == want
    assert {r["prefix"]: r["missing_codes"] for r in svc.audit_roster_assets(PACK_ROSTER)} == want
    est = estimate_batch(GenerationParams(character_expr="mna", pose_expr=",".join(want["mna"]), roster=PACK_ROSTER))
    assert est.to_make == 3


def test_archives_do_not_count(projects):
    assets = projects / PACK_ROSTER / "assets"
    for folder in ("hru/_legacy", "hru/_trash", "_legacy/2027-01-01/hru", "hru_origin"):
        _touch(assets / folder / "hru_001_인사.webp")
        _touch(assets / folder / "sample.webp")
    assert scan_character_assets(assets / "hru", assets / "hru_origin", "hru") == []
    assert scan_character_variant_groups(assets / "hru", assets / "hru_origin", "hru") == []
    assert scan_misc_assets_in_roster(projects / PACK_ROSTER) == []
    assert "001" in asset_mod.default_asset_service.get_missing_poses_by_character(PACK_ROSTER)["hru"]
    assert mobile_viewer.get_mobile_gallery_data(PACK_ROSTER)["items"] == []


# ── 작은 것과 검열 기본값 ──
def test_three_person_pose_without_partner_is_explained(projects):
    est = estimate_batch(GenerationParams(character_expr="hru", pose_expr="P14", roster=CORE_ROSTER))
    assert est.total == 0 and est.needs_partner == ["P14"]
    assert partner_notice(est.needs_partner).startswith("상대 캐릭터를 입력하세요")
    est = estimate_batch(GenerationParams(character_expr="hru", pose_expr="P14", roster=CORE_ROSTER, co_char="mna"))
    assert est.total == 1 and est.needs_partner == []


def test_pack_grade_choices_are_pairs_only():
    assert pair_pose_picker.grade_options(pairs_only=True)
    assert all(key.endswith("-pairs") for key in pair_pose_picker.grade_options(pairs_only=True))


def test_censor_is_off_by_default_everywhere():
    assert GenerationParams(character_expr="a", pose_expr="000").censor is False
    assert RerollRequest(char="a", code="000").censor is False and FillMissingRequest().censor is False
    gui = Path(pair_pose_picker.__file__).resolve().parents[1]
    sources = [*gui.rglob("*.py"), gui / "static" / "mobile_viewer.js"]
    assert not [p.name for p in sources if "censor=True" in p.read_text(encoding="utf-8") or "censor: true" in p.read_text(encoding="utf-8")]
