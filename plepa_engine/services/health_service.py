"""
plepa_engine.services.health_service
플에파 통합 진단 서비스 (HealthService). 애니마 항목을 먼저, 공통 항목을 뒤에 봅니다.
"""

from __future__ import annotations

from dataclasses import replace
from typing import List

from plepa_engine.comfy_client import ComfyClient
from plepa_engine.comfy_transport import fetch_node_options
from plepa_engine.qa_validator import validate_generated_image
from plepa_engine.services.health_checks_anima import run_anima_checks
from plepa_engine.services.health_checks_core import (
    DiagnosticResult,
    run_character_check,
    run_pose_db_check,
    run_precheck_check,
)
from plepa_engine.services.health_checks_ops import (
    format_diagnostics_table_impl,
    run_audit_check,
    run_auto_qc_check,
    run_comfy_check,
    run_gui_sync_check,
)


class HealthService:
    """플에파 통합 진단기."""

    def __init__(self, comfy_host: str = "127.0.0.1:8188"):
        self.comfy_host = comfy_host

    def run_full_diagnostics(self, check_comfy: bool = True) -> List[DiagnosticResult]:
        """애니마 진단과 공통 진단을 차례로 돌리고 번호를 이어 붙입니다."""
        results = run_anima_checks(ComfyClient(host=self.comfy_host) if check_comfy else None, fetch_node_options)
        results += [
            run_pose_db_check(),
            run_character_check(),
            run_precheck_check(),
            run_auto_qc_check(validate_generated_image),
            run_audit_check(),
            run_gui_sync_check(),
        ]
        if check_comfy:
            results.append(run_comfy_check(self.comfy_host, ComfyClient))
        return [replace(r, stage_index=n) for n, r in enumerate(results, start=1)]


def format_diagnostics_table(results: List[DiagnosticResult]) -> str:
    """진단 결과를 터미널에 출력할 표 문자열로 바꿉니다."""
    return format_diagnostics_table_impl(results)


default_health_service = HealthService()
