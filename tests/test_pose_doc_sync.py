"""
tests/test_pose_doc_sync.py
포즈 DB(SSOT) ↔ POSE_MAPPING.md 문서 간 실시간 동기화 상태를 검증하는 단위 테스트.
GEMINI.md 제3조(포즈 매핑 문서 실시간 동기화 원칙) 준수 여부를 자동화하여 검증합니다.
"""

import pytest

from plepa_engine.config import ROOT_DIR
from plepa_engine.services.pose_service import default_pose_service
from plepa_engine.precheck import check_pose_doc_sync, run_pregeneration_check


def test_root_pose_mapping_sync():
    """루트 POSE_MAPPING.md가 SDXL 포즈 DB의 모든 3자리 코드를 100% 포함하는지 검증."""
    doc_path = ROOT_DIR / "POSE_MAPPING.md"
    assert doc_path.exists(), "루트 POSE_MAPPING.md가 존재해야 합니다."

    ok, missing = default_pose_service.check_pose_doc_sync(doc_path=doc_path)
    assert ok, f"POSE_MAPPING.md에 누락된 포즈 코드가 있습니다: {missing}"
    assert len(missing) == 0


def test_check_pose_doc_sync_detects_missing(tmp_path):
    """일부 코드가 누락된 임시 문서를 검증했을 때 누락 코드가 정상 감지되는지 검증."""
    fake_doc = tmp_path / "FAKE_MAPPING.md"
    # 000, 001만 포함된 문서 작성
    fake_doc.write_text("# Fake Mapping\n000_평상\n001_미소\n", encoding="utf-8")

    ok, missing = default_pose_service.check_pose_doc_sync(doc_path=fake_doc)
    assert not ok
    assert len(missing) > 0
    assert "000" not in missing
    assert "001" not in missing
    assert "002" in missing


def test_precheck_includes_doc_sync():
    """precheck 실행 시 문서 동기화 검증이 정상 통과하는지 확인."""
    ok, missing = check_pose_doc_sync()
    assert ok and missing == []

    report = run_pregeneration_check("campus")
    doc_sync_errors = [err for err in report.errors if "[문서동기화규칙]" in err]
    assert len(doc_sync_errors) == 0, f"사전 점검에서 문서 동기화 위반 감지: {doc_sync_errors}"


@pytest.mark.parametrize("rel_path", [
    "flux_batch_generator.py", "plepa_engine/legacy", "data/legacy", "plepa_engine/censor", "plepa_engine/workflow_nodes.py",
    "plepa_engine/checkpoint_service.py", "scripts/archive", "scripts/ml", "scripts/sync_to_kiro.py", "docs/SDXL", "docs/archive",
])
def test_removed_old_parts_stay_removed(rel_path):
    """본진에서 좋은 점을 가져올 때 지운 옛 부품까지 되돌아오지 않는지 확인합니다."""
    assert not (ROOT_DIR / rel_path).exists(), f"지운 것이 돌아왔습니다: {rel_path}. docs/운영/두_폴더_나눔_안내.md를 보세요."
