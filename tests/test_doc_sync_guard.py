"""
tests/test_doc_sync_guard.py
서류 드리프트 감지기(check_doc_sync.py) 및 Git post-commit 훅 설치기(install_git_hooks.py) 회귀·단위 테스트.
"""

from __future__ import annotations

from pathlib import Path

from plepa_engine.config import ROOT_DIR
import scripts.check_doc_sync as check_cli
from scripts.doc_sync_rules import (
    apply_deterministic_fixes,
    check_deprecated_keywords,
    check_guard_and_gemini_sync,
    check_inventory_and_adr_sync,
    check_path_existence,
    compute_affected_docs,
    run_all_doc_sync_checks,
)
import scripts.install_git_hooks as hook_cli


def test_real_repo_has_zero_doc_sync_drift():
    """실제 레포의 Active SSOT 서류·스킬·물리 가드 정합성 드리프트가 0건인지 전체 pytest에서 상시 검증합니다."""
    issues = run_all_doc_sync_checks(ROOT_DIR)
    assert issues == [], check_cli.format_issue_report(issues)


def test_broken_path_and_archive_context_rules(tmp_path: Path):
    """깨진 백틱 경로는 적발하고, 아카이브/이관 맥락 및 와일드카드는 오탐 없이 허용하는지 검증합니다."""
    (tmp_path / "plepa_engine").mkdir()
    (tmp_path / "plepa_engine" / "real_mod.py").write_text("", encoding="utf-8")
    (tmp_path / "docs").mkdir()

    (tmp_path / "README.md").write_text(
        "- 현역 모듈: `plepa_engine/real_mod.py`\n"
        "- 글롭 패턴: `plepa_engine/*.py`\n"
        "- 아카이브 이관 설명: 구 `plepa_engine/old_removed.py`는 이관 완료\n"
        "- 깨진 참조: `plepa_engine/missing_mod.py`\n",
        encoding="utf-8",
    )

    issues = check_path_existence(tmp_path)
    assert len(issues) == 1
    assert issues[0].rule == "BROKEN_PATH"
    assert "missing_mod.py" in issues[0].message


def test_deprecated_keyword_detection_and_retirement_context(tmp_path: Path):
    """폐지 키워드가 현역 안내 본문에 남아 있으면 적발하고 은퇴/폐지 맥락에서는 허용하는지 검증합니다."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "RUNBOOK.md").write_text(
        "- 구 `:8085/inspect` 뷰어는 은퇴 및 아카이브 이관됨\n"
        "- 웹 뷰어 URL: `:8085/inspect`\n"
        "- 스냅샷 구성: `40_CORE_CODE.md` 기본 생성\n",
        encoding="utf-8",
    )
    issues = check_deprecated_keywords(tmp_path)
    terms = [i.message for i in issues]
    assert len(issues) == 2
    assert any(":8085/inspect" in m for m in terms)
    assert any("40_CORE_CODE.md" in m for m in terms)


def test_inventory_adr_sync_fix_and_guard_desync(tmp_path: Path):
    """인벤토리 누락, ADR 범위 지연 + `--fix` 자동 보정, `plepa_guard` ↔ `GEMINI.md` 11장 불일치를 검증합니다."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "AI_HANDOVER_GUIDE.md").write_text("### ADR-116 (2026-11-27)\n", encoding="utf-8")
    (tmp_path / "docs" / "NEW_GUIDE.md").write_text("# new\n", encoding="utf-8")
    (tmp_path / "docs" / "DOCUMENTATION_GUIDE.md").write_text(
        "| **결정이력** | `AI_HANDOVER_GUIDE.md` | Active ADR(`ADR-80~110+`) 요약 |\n"
        "| **가이드** | `DOCUMENTATION_GUIDE.md` | 본문 |\n",
        encoding="utf-8",
    )

    issues = check_inventory_and_adr_sync(tmp_path)
    rules = {i.rule for i in issues}
    assert "INVENTORY_GAP" in rules
    assert "ADR_RANGE_STALE" in rules

    applied = apply_deterministic_fixes(tmp_path)
    assert len(applied) == 1
    fixed_text = (tmp_path / "docs" / "DOCUMENTATION_GUIDE.md").read_text(encoding="utf-8")
    assert "ADR-80~116+" in fixed_text
    assert "| **가이드** | `DOCUMENTATION_GUIDE.md` | 본문 |" in fixed_text

    (tmp_path / ".agents" / "hooks").mkdir(parents=True)
    (tmp_path / ".agents" / "hooks" / "plepa_guard.py").write_text(
        '_BLOCKED_READ_SUBTREES = ("scripts/archive/", "scripts/benchmarks/")\n',
        encoding="utf-8",
    )
    (tmp_path / "GEMINI.md").write_text("## 11. 미니 에이전트\n- `legacy/`만 차단\n", encoding="utf-8")
    guard_issues = check_guard_and_gemini_sync(tmp_path)
    assert len(guard_issues) == 2
    assert all(i.rule == "GUARD_DOC_DESYNC" for i in guard_issues)


def test_diff_mapping_and_git_hook_installer(tmp_path: Path):
    """--diff 파일 매핑과 install_git_hooks의 설치/상태/제거 멱등성을 검증합니다."""
    affected = compute_affected_docs([
        "plepa_engine/services/generation_options.py",
        "plepa_engine/censor/pipeline.py",
    ])
    assert "사용법.txt" in affected
    assert "docs/운영/GUI_GUIDE.md" in affected
    assert "docs/AI_HANDOVER_GUIDE.md" in affected

    fake_git = tmp_path / ".git"
    assert hook_cli.main(["--status", "--git-dir", str(fake_git)]) == 0
    assert not hook_cli.is_hook_installed(fake_git)

    assert hook_cli.main(["--install", "--git-dir", str(fake_git)]) == 0
    assert hook_cli.is_hook_installed(fake_git)
    # 중복 설치 시 블록이 중복 삽입되지 않아야 함
    assert hook_cli.main(["--install", "--git-dir", str(fake_git)]) == 0
    hook_text = (fake_git / "hooks" / "post-commit").read_text(encoding="utf-8")
    assert hook_text.count("PLEPA AUTO CONTEXT SNAPSHOT") == 2  # START + END 1쌍
    assert "export_context.py" in hook_text

    assert hook_cli.main(["--uninstall", "--git-dir", str(fake_git)]) == 0
    assert not hook_cli.is_hook_installed(fake_git)


# ---------------------------------------------------------------------------
# --strict 확장 규칙 (doc_facts / doc_claim_rules) — tmp_path 합성 픽스처 전용
# ---------------------------------------------------------------------------

import json

from scripts.doc_claim_rules import (
    check_doc_line_budgets,
    check_numeric_claims,
    check_runbook_archive_commands,
    check_scripts_readme_index,
    run_extended_doc_checks,
)
from scripts.doc_facts import collect_doc_facts


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _make_option_modules(root: Path) -> None:
    svc = root / "plepa_engine" / "services"
    _write(svc / "__init__.py", "")
    _write(
        svc / "generation_options.py",
        "from typing import Any, Dict, List\n"
        "from plepa_engine.services.controlnet_options import CONTROLNET_OPTION_SPECS\n"
        "from plepa_engine.services.multi_char_options import MULTI_CHAR_OPTION_SPECS\n"
        "from plepa_engine.services.missing_options import MISSING_SPECS\n"
        "GENERATION_OPTION_SPECS: List[Dict[str, Any]] = [\n"
        "    {'key': 'a'}, {'key': 'b'}, {'key': 'c'},\n"
        "    *CONTROLNET_OPTION_SPECS,\n"
        "    *MULTI_CHAR_OPTION_SPECS,\n"
        "    *MISSING_SPECS,\n"
        "]\n",
    )
    _write(svc / "controlnet_options.py", "CONTROLNET_OPTION_SPECS = [{'key': 'cn1'}, {'key': 'cn2'}]\n")
    # 순환 참조(자기 자신 import)도 무한루프 없이 처리되어야 함
    _write(
        svc / "multi_char_options.py",
        "from plepa_engine.services.multi_char_options import MULTI_CHAR_OPTION_SPECS as SELF\n"
        "MULTI_CHAR_OPTION_SPECS: list = [{'key': 'mc1'}, *SELF]\n",
    )


def test_ast_option_count_annassign_starred_and_cycles(tmp_path: Path):
    """AnnAssign/Assign 리스트 원소 수와 *IMPORTED 스타 언패킹 추적, 누락 모듈·순환 방지를 검증합니다."""
    _make_option_modules(tmp_path)
    facts = collect_doc_facts(tmp_path)
    assert facts.option_count == 6  # 3 + cn 2 + mc 1 + missing 0

    empty = collect_doc_facts(tmp_path / "nowhere")
    assert empty.option_count == 0 and empty.active_scripts == () and empty.pose_total == 0


def test_pose_db_nested_counting_and_inventory_facts(tmp_path: Path):
    """포즈 DB 섹션별 중첩 엔트리/deprecated 집계와 스크립트·스킬·줄 수 실측을 검증합니다."""
    db = {
        "_meta": {"x": {"status": "deprecated"}},
        "standing": {"p1": {"status": "active"}, "p2": {"status": "deprecated"}, "note": "skip"},
        "sitting": {"p3": {}},
    }
    _write(tmp_path / "data" / "sdxl_pose_database.json", json.dumps(db, ensure_ascii=False))
    _write(tmp_path / "scripts" / "b_tool.py", "")
    _write(tmp_path / "scripts" / "a_tool.py", "")
    _write(tmp_path / "scripts" / "__init__.py", "")
    _write(tmp_path / ".agents" / "skills" / "alpha" / "SKILL.md", "# a\n")
    (tmp_path / ".agents" / "skills" / "no_skill_md").mkdir(parents=True)
    _write(tmp_path / "docs" / "개발일지.md", "a\nb\nc\n")

    facts = collect_doc_facts(tmp_path)
    assert (facts.pose_total, facts.pose_active, facts.pose_deprecated) == (3, 2, 1)
    assert facts.active_scripts == ("a_tool.py", "b_tool.py")
    assert facts.active_skills == ("alpha",)
    assert facts.doc_line_counts == {"docs/개발일지.md": 3}


def test_numeric_claim_drift_with_adr_and_ignore_exemptions(tmp_path: Path):
    """옵션/스킬/포즈 수치 드리프트를 적발하고 ADR 이력·ignore 마커 줄은 면제하는지 검증합니다."""
    _make_option_modules(tmp_path)
    _write(tmp_path / ".agents" / "skills" / "s1" / "SKILL.md", "")
    _write(tmp_path / ".agents" / "skills" / "s2" / "SKILL.md", "")
    _write(tmp_path / "data" / "sdxl_pose_database.json", json.dumps({"sec": {"a": {}, "b": {}}}))
    _write(
        tmp_path / "README.md",
        "- GENERATION_OPTION_SPECS 6종 옵션\n"
        "- 삼위일체 옵션 레지스트리 9종\n"
        "- .agents/skills 현역 스킬 5개\n"
        "- sdxl_pose_database.json 코어 DB 7개 키\n"
        "- **ADR-120**: GENERATION_OPTION_SPECS 4종 당시 기록\n"
        "- .agents/skills 3종 과거 수치 <!-- doc-sync:ignore -->\n"
        "- 코어 DB 2키 정상\n",
    )
    facts = collect_doc_facts(tmp_path)
    issues = check_numeric_claims(tmp_path, facts)
    found = sorted((i.rule, i.line_no) for i in issues)
    assert found == [("OPTION_COUNT_DRIFT", 2), ("POSE_COUNT_DRIFT", 4), ("SKILL_COUNT_DRIFT", 3)]


def test_scripts_readme_bidirectional_missing_and_ghost(tmp_path: Path):
    """scripts/README.md 누락(현역 미색인)과 유령(존재하지 않는 색인) 항목을 양방향으로 검증합니다."""
    _write(tmp_path / "scripts" / "listed.py", "")
    _write(tmp_path / "scripts" / "unlisted.py", "")
    _write(
        tmp_path / "scripts" / "README.md",
        "# scripts\n"
        "## 1. 현역 스크립트\n"
        "- `listed.py`: 사용\n"
        "- `ghost.py`: 삭제됨\n"
        "- `archive/old.py` 슬래시 경로는 제외\n"
        "## 2. 아카이브\n"
        "- `retired.py`: 2장은 유령 검사 제외\n",
    )
    issues = check_scripts_readme_index(tmp_path, collect_doc_facts(tmp_path))
    pairs = sorted((i.rule, i.message.split("`")[1]) for i in issues)
    assert pairs == [("SCRIPT_INDEX_GHOST", "ghost.py"), ("SCRIPT_INDEX_MISSING", "unlisted.py")]
    assert check_scripts_readme_index(tmp_path / "none", collect_doc_facts(tmp_path)) == []


def test_runbook_archive_execution_check(tmp_path: Path):
    """RUNBOOK의 scripts/archive/*.py 실행 안내는 적발하고 주석/ignore 줄은 허용하는지 검증합니다."""
    _write(
        tmp_path / "docs" / "운영" / "RUNBOOK.md",
        "# scripts/archive/old_tool.py 제목은 허용\n"
        "python scripts/archive/legacy/run_old.py --x\n"
        "python scripts/archive/skip.py <!-- doc-sync:ignore -->\n"
        "python scripts/check_doc_sync.py\n",
    )
    issues = check_runbook_archive_commands(tmp_path)
    assert [(i.rule, i.line_no) for i in issues] == [("ARCHIVED_CMD_IN_RUNBOOK", 2)]


def test_doc_line_budgets(tmp_path: Path):
    """핸드오버 가이드 220줄·개발일지 400줄 예산 초과만 적발하는지 검증합니다."""
    _write(tmp_path / "docs" / "AI_HANDOVER_GUIDE.md", "x\n" * 221)
    _write(tmp_path / "docs" / "개발일지.md", "y\n" * 400)
    issues = check_doc_line_budgets(tmp_path, collect_doc_facts(tmp_path))
    assert [(i.rule, i.file_path) for i in issues] == [("DOC_LINE_BUDGET", "docs/AI_HANDOVER_GUIDE.md")]


def test_cli_strict_json_exit_codes(tmp_path: Path, capsys):
    """--strict --json 출력이 순수 JSON이며 드리프트 유무에 따라 종료 코드 0/1을 반환하는지 검증합니다."""
    _write(tmp_path / "docs" / "DOCUMENTATION_GUIDE.md", "| 가이드 | DOCUMENTATION_GUIDE.md | 본문 |\n")
    _write(tmp_path / "README.md", "# 합성 레포\n")

    assert check_cli.main(["--root", str(tmp_path), "--strict", "--json", "--fix"]) == 0
    clean = json.loads(capsys.readouterr().out)
    assert clean == {"ok": True, "total": 0, "issues": []}
    assert run_extended_doc_checks(tmp_path) == []

    _write(tmp_path / "docs" / "AI_HANDOVER_GUIDE.md", "핸드오버\n" * 230)
    guide = tmp_path / "docs" / "DOCUMENTATION_GUIDE.md"
    guide.write_text(guide.read_text(encoding="utf-8") + "| 결정이력 | AI_HANDOVER_GUIDE.md | 요약 |\n", encoding="utf-8")

    # 기본(비 strict) 모드는 확장 규칙을 실행하지 않음
    assert check_cli.main(["--root", str(tmp_path), "--quiet"]) == 0
    capsys.readouterr()

    assert check_cli.main(["--root", str(tmp_path), "--strict", "--json"]) == 1
    out = capsys.readouterr().out
    payload = json.loads(out)
    assert payload["ok"] is False and payload["total"] == 1
    assert payload["issues"][0]["rule"] == "DOC_LINE_BUDGET"
    assert set(payload["issues"][0]) == {"rule", "file_path", "line_no", "message", "fix_hint"}
    assert "줄 수" in out  # ensure_ascii=False → 한글 원문 유지
