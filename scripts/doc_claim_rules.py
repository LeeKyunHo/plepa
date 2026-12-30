"""
scripts/doc_claim_rules.py
--strict 모드 확장 규칙: 서류 수치 주장 ↔ 실측 사실(doc_facts) 대조, scripts/README.md 양방향 색인,
RUNBOOK 아카이브 스크립트 실행 금지, 핸드오버/개발일지 줄 수 예산 검사. 표준 라이브러리만 사용합니다.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import List, Optional, Pattern, Tuple

from scripts.doc_facts import DocFacts, collect_doc_facts
from scripts.doc_sync_rules import DocDriftIssue

CLAIM_DOCS: Tuple[str, ...] = (
    "README.md",
    "docs/AI_HANDOVER_GUIDE.md",
    "docs/플에파_기능명세.md",
    "docs/운영/GUI_GUIDE.md",
    "docs/DOCUMENTATION_GUIDE.md",
    "docs/운영/RUNBOOK.md",
)
IGNORE_MARKER = "<!-- doc-sync:ignore -->"
DOC_LINE_BUDGETS: Tuple[Tuple[str, int], ...] = (
    ("docs/AI_HANDOVER_GUIDE.md", 220),
    ("docs/개발일지.md", 400),
)

_OPTION_TRIGGER_RE = re.compile(r"삼위일체.*옵션")
_OPTION_NUM_RE = re.compile(r"(\d+)\s*종")
_SKILL_NUM_RE = re.compile(r"(\d+)\s*(?:종|개)")
_POSE_NUM_RE = re.compile(r"(\d+)\s*(?:개\s*)?키")
_SCRIPT_TOKEN_RE = re.compile(r"`([A-Za-z0-9_]+\.py)`")
_ARCHIVE_CMD_RE = re.compile(r"scripts/archive/[\w./-]+\.py")


def _read_lines(path: Path) -> Optional[List[str]]:
    if not path.is_file():
        return None
    try:
        return path.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None


def _is_claim_exempt(line: str) -> bool:
    return line.lstrip().startswith("- **ADR-") or IGNORE_MARKER in line


def _mismatches(pattern: Pattern[str], line: str, expected: int) -> List[int]:
    return [int(m.group(1)) for m in pattern.finditer(line) if int(m.group(1)) != expected]


def check_numeric_claims(root_dir: Path, facts: DocFacts) -> List[DocDriftIssue]:
    """선언적 수치 주장(옵션 N종 / 스킬 N종 / 포즈 DB N개 키)을 실측값과 대조합니다."""
    issues: List[DocDriftIssue] = []
    skill_count = len(facts.active_skills)
    for rel in CLAIM_DOCS:
        lines = _read_lines(root_dir / rel)
        if lines is None:
            continue
        for line_no, line in enumerate(lines, 1):
            if _is_claim_exempt(line):
                continue
            checks = []
            if facts.option_count > 0 and ("GENERATION_OPTION_SPECS" in line or _OPTION_TRIGGER_RE.search(line)):
                checks.append(("OPTION_COUNT_DRIFT", _OPTION_NUM_RE, facts.option_count, "GENERATION_OPTION_SPECS 옵션 수"))
            if skill_count > 0 and ".agents/skills" in line:
                checks.append(("SKILL_COUNT_DRIFT", _SKILL_NUM_RE, skill_count, ".agents/skills 현역 스킬 수"))
            if facts.pose_total > 0 and ("sdxl_pose_database.json" in line or "코어 DB" in line):
                checks.append(("POSE_COUNT_DRIFT", _POSE_NUM_RE, facts.pose_total, "포즈 코어 DB 키 수"))
            for rule, pattern, expected, label in checks:
                for claimed in _mismatches(pattern, line, expected):
                    issues.append(DocDriftIssue(
                        rule=rule,
                        file_path=rel,
                        line_no=line_no,
                        message=f"{label} 주장 {claimed} ≠ 실측 {expected}",
                        fix_hint=f"수치를 {expected}(으)로 갱신하거나 역사 서술이면 `{IGNORE_MARKER}` 표기",
                    ))
    return issues


def _extract_section_one(lines: List[str]) -> List[Tuple[int, str]]:
    out: List[Tuple[int, str]] = []
    inside = False
    for line_no, line in enumerate(lines, 1):
        if line.startswith("## "):
            if inside:
                break
            inside = line.startswith("## 1.")
            continue
        if inside:
            out.append((line_no, line))
    return out


def check_scripts_readme_index(root_dir: Path, facts: DocFacts) -> List[DocDriftIssue]:
    """scripts/README.md ↔ scripts/*.py 양방향 색인(누락/유령)을 검사합니다."""
    rel = "scripts/README.md"
    lines = _read_lines(root_dir / rel)
    if lines is None:
        return []
    issues: List[DocDriftIssue] = []
    text = "\n".join(lines)
    for name in facts.active_scripts:
        if name not in text:
            issues.append(DocDriftIssue(
                rule="SCRIPT_INDEX_MISSING",
                file_path=rel,
                line_no=0,
                message=f"현역 스크립트 `{name}`이(가) scripts/README.md 색인에 없음",
                fix_hint=f"## 1. 섹션에 `{name}` 항목과 용도를 추가",
            ))
    active = set(facts.active_scripts)
    for line_no, line in _extract_section_one(lines):
        for match in _SCRIPT_TOKEN_RE.finditer(line):
            name = match.group(1)
            if "/" in name or name in active or (root_dir / "scripts" / name).is_file():
                continue
            issues.append(DocDriftIssue(
                rule="SCRIPT_INDEX_GHOST",
                file_path=rel,
                line_no=line_no,
                message=f"색인된 `{name}`이(가) scripts/ 직속에 존재하지 않음",
                fix_hint="항목을 삭제하거나 아카이브 섹션으로 이동",
            ))
    return issues


def check_runbook_archive_commands(root_dir: Path) -> List[DocDriftIssue]:
    """RUNBOOK에서 scripts/archive/ 하위 스크립트 실행 안내를 금지합니다."""
    rel = "docs/운영/RUNBOOK.md"
    lines = _read_lines(root_dir / rel)
    if lines is None:
        return []
    issues: List[DocDriftIssue] = []
    for line_no, line in enumerate(lines, 1):
        if line.lstrip().startswith("#") or IGNORE_MARKER in line:
            continue
        for match in _ARCHIVE_CMD_RE.finditer(line):
            issues.append(DocDriftIssue(
                rule="ARCHIVED_CMD_IN_RUNBOOK",
                file_path=rel,
                line_no=line_no,
                message=f"아카이브 스크립트 실행 안내 `{match.group(0)}` 감지",
                fix_hint="현역 대체 스크립트로 교체하거나 해당 줄을 제거",
            ))
    return issues


def check_doc_line_budgets(root_dir: Path, facts: DocFacts) -> List[DocDriftIssue]:
    """핸드오버 가이드/개발일지 줄 수 예산 초과를 검사합니다."""
    issues: List[DocDriftIssue] = []
    for rel, budget in DOC_LINE_BUDGETS:
        count = facts.doc_line_counts.get(rel)
        if count is not None and count > budget:
            issues.append(DocDriftIssue(
                rule="DOC_LINE_BUDGET",
                file_path=rel,
                line_no=count,
                message=f"줄 수 {count} > 예산 {budget}",
                fix_hint="오래된 항목을 아카이브 서류로 이관하여 예산 이내로 축약",
            ))
    return issues


def run_extended_doc_checks(root_dir: Path) -> List[DocDriftIssue]:
    """--strict 확장 규칙 전체를 실행합니다."""
    root_dir = Path(root_dir)
    facts = collect_doc_facts(root_dir)
    issues: List[DocDriftIssue] = []
    issues.extend(check_numeric_claims(root_dir, facts))
    issues.extend(check_scripts_readme_index(root_dir, facts))
    issues.extend(check_runbook_archive_commands(root_dir))
    issues.extend(check_doc_line_budgets(root_dir, facts))
    return issues
