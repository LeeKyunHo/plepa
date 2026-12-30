"""
plepa_engine.services.health_checks_core
공통 진단 가운데 번호 포즈, 캐릭터, 사전 점검을 맡습니다.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import List

from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.pose_service import default_pose_service


@dataclass
class DiagnosticResult:
    """단일 진단 항목 결과."""
    stage_index: int
    category: str
    name: str
    status: str  # "PASS", "WARN", "FAIL"
    message: str
    duration_ms: float
    details: List[str] = field(default_factory=list)

    @property
    def is_pass(self) -> bool:
        return self.status == "PASS"

    @property
    def is_warn(self) -> bool:
        return self.status == "WARN"

    @property
    def is_fail(self) -> bool:
        return self.status == "FAIL"


def run_pose_db_check() -> DiagnosticResult:
    """번호 포즈 및 프리셋(sample10, campus_108 등) 무결성 검증."""
    t0 = time.perf_counter()
    details: List[str] = []
    try:
        db = default_pose_service.load_pose_db(engine="sdxl", roster="campus")
        total_poses = len(db)
        details.append(f"번호 포즈 총 {total_poses}종 로드 완료")
        if total_poses < 80:
            raise ValueError(f"포즈 항목 수가 기준(80종) 미만입니다: {total_poses}개")

        for a in ("000", "080", "150"):
            if a not in db:
                raise KeyError(f"핵심 앵커 포즈 '{a}'가 DB에 누락되었습니다.")
        details.append("핵심 앵커 포즈 존재 확인")

        sample10_codes = default_pose_service.resolve_pose_codes("sample10", db)
        if len(sample10_codes) != 10:
            raise ValueError(f"'sample10' 프리셋이 10종이 아닌 {len(sample10_codes)}종으로 해석됨")
        details.append(f"'sample10' 골든 샘플러 프리셋 해석 성공 ({len(sample10_codes)}종)")

        campus_codes = default_pose_service.resolve_pose_codes("campus_108", db)
        if len(campus_codes) < 100:
            raise ValueError(f"'campus_108' 프리셋 수량 이상: {len(campus_codes)}종")
        details.append(f"'campus_108' 마스터 세트 해석 성공 ({len(campus_codes)}종)")

        return DiagnosticResult(
            stage_index=1,
            category="포즈 DB & 프리셋",
            name="번호 포즈와 프리셋 세트 무결성",
            status="PASS",
            message=f"포즈 {total_poses}종 및 프리셋(sample10 외) 전수 무결",
            duration_ms=(time.perf_counter() - t0) * 1000.0,
            details=details,
        )
    except Exception as e:
        return DiagnosticResult(
            stage_index=1,
            category="포즈 DB & 프리셋",
            name="번호 포즈와 프리셋 세트 무결성",
            status="FAIL",
            message=f"포즈 DB 진단 실패: {e}",
            duration_ms=(time.perf_counter() - t0) * 1000.0,
            details=details + [str(e)],
        )


def run_character_check() -> DiagnosticResult:
    """캐릭터 설정 및 로스터 무결성 검증 (접두사 고유성, 필수 외형 필드)."""
    t0 = time.perf_counter()
    details: List[str] = []
    try:
        rosters = default_character_service.list_rosters(include_legacy=False)
        legacy_rosters = [r for r in default_character_service.list_rosters(include_legacy=True) if r not in rosters]
        details.append(f"활성 로스터: {', '.join(rosters)}" + (f" (레거시 분리: {', '.join(legacy_rosters)})" if legacy_rosters else ""))

        chars = default_character_service.list_characters(roster="campus")
        if not chars:
            raise ValueError("기본 'campus' 로스터에 등록된 캐릭터가 없습니다.")
        prefixes = set()
        for _, c_schema, _ in chars:
            if not c_schema.prefix:
                raise ValueError(f"캐릭터 '{c_schema.name}'에 prefix가 누락되었습니다.")
            if c_schema.prefix in prefixes:
                raise ValueError(f"중복된 prefix 발견: '{c_schema.prefix}'")
            prefixes.add(c_schema.prefix)
            if not c_schema.appearance or not c_schema.appearance.face_and_hair or not c_schema.appearance.physique:
                raise ValueError(f"캐릭터 '{c_schema.name}' 필수 외형 필드 누락")
        details.append(f"기본 'campus' 로스터 {len(chars)}명 캐릭터 외형 필드 및 prefix 고유성 검증 완료")

        if "spy" in rosters:
            spy_chars = default_character_service.list_characters(roster="spy")
            details.append(f"'spy' 로스터 {len(spy_chars)}명 캐릭터 로드 성공")

        return DiagnosticResult(
            stage_index=2,
            category="캐릭터 & 로스터",
            name="캐릭터 프로필 및 로스터 설정 무결성",
            status="PASS",
            message=f"로스터 {len(rosters)}개, 'campus' {len(chars)}명 전원 유효",
            duration_ms=(time.perf_counter() - t0) * 1000.0,
            details=details,
        )
    except Exception as e:
        return DiagnosticResult(
            stage_index=2,
            category="캐릭터 & 로스터",
            name="캐릭터 프로필 및 로스터 설정 무결성",
            status="FAIL",
            message=f"캐릭터/로스터 진단 실패: {e}",
            duration_ms=(time.perf_counter() - t0) * 1000.0,
            details=details + [str(e)],
        )


def run_precheck_check() -> DiagnosticResult:
    """이미지 생산 사전 점검 (캐릭터 × 포즈 조합 전수 시뮬레이션)."""
    t0 = time.perf_counter()
    details: List[str] = []
    try:
        from plepa_engine.precheck import run_pregeneration_check
        report = run_pregeneration_check("campus")
        details.append(
            f"사전 점검 완료: 캐릭터 {report.total_characters}명 × 포즈 {report.total_poses}종 = {report.total_combinations_checked}개 조합"
        )
        if not report.passed:
            err_msg = "\n".join(report.errors[:3])
            raise ValueError(f"사전 점검 불합격 (총 {len(report.errors)}건 오류): {err_msg}")
        return DiagnosticResult(
            stage_index=3,
            category="사전 점검",
            name="이미지 생산 사전 무결성 점검 (Precheck)",
            status="PASS",
            message=f"{report.total_combinations_checked}개 조합 무결성 100% 합격",
            duration_ms=(time.perf_counter() - t0) * 1000.0,
            details=details,
        )
    except Exception as e:
        return DiagnosticResult(
            stage_index=3,
            category="사전 점검",
            name="이미지 생산 사전 무결성 점검 (Precheck)",
            status="FAIL",
            message=f"사전 점검 실패: {e}",
            duration_ms=(time.perf_counter() - t0) * 1000.0,
            details=details + [str(e)],
        )
