"""scripts/sync_assets_legacy.py 단위 테스트."""

from __future__ import annotations

from pathlib import Path

from scripts.sync_assets_legacy import sync_assets_with_legacy


def test_sync_archives_changed_skips_identical_and_protects_origin(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "assets"
    (src / "mna" / "01_normal").mkdir(parents=True)
    (src / "mna_origin").mkdir(parents=True)
    (dst / "mna" / "01_normal").mkdir(parents=True)
    (dst / "mna_origin").mkdir(parents=True)

    # 동일 파일 (레거시 이동 안 됨)
    (src / "mna" / "01_normal" / "same.webp").write_bytes(b"SAME")
    (dst / "mna" / "01_normal" / "same.webp").write_bytes(b"SAME")

    # 변경된 파일 (기존은 _legacy/<date>/ 로 이동, 새 파일이 활성 자리 차지)
    (src / "mna" / "01_normal" / "changed.webp").write_bytes(b"NEW_DATA")
    (dst / "mna" / "01_normal" / "changed.webp").write_bytes(b"OLD_DATA")

    # 신규 파일
    (src / "mna" / "01_normal" / "brand_new.webp").write_bytes(b"FRESH")

    # *_origin 보호 확인
    (src / "mna_origin" / "orig.webp").write_bytes(b"OVERRIDE")
    (dst / "mna_origin" / "orig.webp").write_bytes(b"KEEP_ORIGIN")

    res = sync_assets_with_legacy(src, dst, archive_date="2027-01-01")
    assert res["moved_to_legacy_and_replaced"] == 1
    assert res["newly_added"] == 1
    assert res["skipped_identical"] == 1
    assert (dst / "mna" / "01_normal" / "changed.webp").read_bytes() == b"NEW_DATA"
    assert (dst / "_legacy" / "2027-01-01" / "mna" / "01_normal" / "changed.webp").read_bytes() == b"OLD_DATA"
    assert (dst / "mna" / "01_normal" / "brand_new.webp").read_bytes() == b"FRESH"
    assert (dst / "mna_origin" / "orig.webp").read_bytes() == b"KEEP_ORIGIN"


def test_sync_same_day_duplicate_uses_suffix(tmp_path: Path) -> None:
    src = tmp_path / "src"
    dst = tmp_path / "assets"
    (src / "sra").mkdir(parents=True)
    (dst / "sra").mkdir(parents=True)
    (dst / "sra" / "a.webp").write_bytes(b"V1")
    (src / "sra" / "a.webp").write_bytes(b"V2")
    sync_assets_with_legacy(src, dst, archive_date="2027-01-01")

    (src / "sra" / "a.webp").write_bytes(b"V3")
    sync_assets_with_legacy(src, dst, archive_date="2027-01-01")

    assert (dst / "sra" / "a.webp").read_bytes() == b"V3"
    assert (dst / "_legacy" / "2027-01-01" / "sra" / "a.webp").read_bytes() == b"V1"
    assert (dst / "_legacy" / "2027-01-01" / "sra" / "a_2.webp").read_bytes() == b"V2"
