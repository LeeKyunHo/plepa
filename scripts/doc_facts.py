"""
scripts/doc_facts.py
서류 수치 주장(옵션 수·스킬 수·포즈 DB 키 수 등)을 검증하기 위한 레포 실측 사실(Fact) 수집기.
표준 라이브러리만 사용하며 엔진 모듈을 import하지 않고 AST/파일시스템/JSON으로만 집계합니다.
"""

from __future__ import annotations

import ast
import dataclasses
import json
from pathlib import Path
from typing import Dict, FrozenSet, Optional, Tuple

GENERATION_OPTIONS_REL = "plepa_engine/services/generation_options.py"
GENERATION_SPECS_NAME = "GENERATION_OPTION_SPECS"
POSE_DB_REL = "data/sdxl_pose_database.json"
LINE_COUNT_DOCS: Tuple[str, ...] = ("docs/AI_HANDOVER_GUIDE.md", "docs/개발일지.md")


@dataclasses.dataclass(frozen=True)
class DocFacts:
    option_count: int
    active_scripts: Tuple[str, ...]
    active_skills: Tuple[str, ...]
    pose_total: int
    pose_active: int
    pose_deprecated: int
    doc_line_counts: Dict[str, int]


def _parse_module(path: Path) -> Optional[ast.Module]:
    try:
        return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    except (OSError, SyntaxError, ValueError, UnicodeDecodeError):
        return None


def _find_list_value(tree: ast.Module, var_name: str) -> Optional[ast.expr]:
    """모듈 최상위의 `NAME = [...]` 또는 `NAME: T = [...]` 값 노드를 찾습니다 (마지막 할당 우선)."""
    found: Optional[ast.expr] = None
    for node in tree.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == var_name for t in node.targets):
                found = node.value
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == var_name and node.value is not None:
                found = node.value
    return found


def _resolve_import(root_dir: Path, module_path: Path, tree: ast.Module, name: str) -> Optional[Tuple[Path, str]]:
    """`from x.y import NAME [as ALIAS]`를 root_dir 내부 파일 경로와 원본 이름으로 해석합니다."""
    for node in tree.body:
        if not isinstance(node, ast.ImportFrom):
            continue
        for alias in node.names:
            if (alias.asname or alias.name) != name:
                continue
            if node.level:
                base = module_path.parent
                for _ in range(node.level - 1):
                    base = base.parent
            else:
                base = root_dir
            parts = (node.module or "").split(".") if node.module else []
            target = base.joinpath(*parts) if parts else base
            for cand in (target.with_suffix(".py") if parts else None, target / "__init__.py"):
                if cand is not None and cand.is_file():
                    try:
                        cand.resolve().relative_to(root_dir.resolve())
                    except ValueError:
                        return None
                    return cand, alias.name
            return None
    return None


def _count_list_elements(root_dir: Path, module_path: Path, var_name: str, visited: FrozenSet[Tuple[str, str]]) -> int:
    """리스트 원소 수를 AST로 집계하며 `*IMPORTED`/`*LOCAL` 스타 언패킹을 재귀 추적합니다 (순환 방지)."""
    key = (str(module_path.resolve()), var_name)
    if key in visited or not module_path.is_file():
        return 0
    visited = visited | {key}
    tree = _parse_module(module_path)
    if tree is None:
        return 0
    value = _find_list_value(tree, var_name)
    if not isinstance(value, (ast.List, ast.Tuple)):
        return 0
    total = 0
    for elt in value.elts:
        if isinstance(elt, ast.Starred):
            if not isinstance(elt.value, ast.Name):
                continue
            ref = elt.value.id
            if _find_list_value(tree, ref) is not None:
                total += _count_list_elements(root_dir, module_path, ref, visited)
                continue
            resolved = _resolve_import(root_dir, module_path, tree, ref)
            if resolved is not None:
                total += _count_list_elements(root_dir, resolved[0], resolved[1], visited)
        else:
            total += 1
    return total


def count_generation_options(root_dir: Path) -> int:
    return _count_list_elements(root_dir, root_dir / GENERATION_OPTIONS_REL, GENERATION_SPECS_NAME, frozenset())


def _collect_active_scripts(root_dir: Path) -> Tuple[str, ...]:
    scripts_dir = root_dir / "scripts"
    if not scripts_dir.is_dir():
        return ()
    return tuple(sorted(p.name for p in scripts_dir.glob("*.py") if p.is_file() and p.name != "__init__.py"))


def _collect_active_skills(root_dir: Path) -> Tuple[str, ...]:
    skills_dir = root_dir / ".agents" / "skills"
    if not skills_dir.is_dir():
        return ()
    return tuple(sorted(p.name for p in skills_dir.iterdir() if p.is_dir() and (p / "SKILL.md").is_file()))


def _collect_pose_counts(root_dir: Path) -> Tuple[int, int, int]:
    db_path = root_dir / POSE_DB_REL
    if not db_path.is_file():
        return 0, 0, 0
    try:
        data = json.loads(db_path.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError):
        return 0, 0, 0
    if not isinstance(data, dict):
        return 0, 0, 0
    total = deprecated = 0
    for key, section in data.items():
        if str(key).startswith("_") or not isinstance(section, dict):
            continue
        for entry in section.values():
            if isinstance(entry, dict):
                total += 1
                if entry.get("status") == "deprecated":
                    deprecated += 1
    return total, total - deprecated, deprecated


def _collect_doc_line_counts(root_dir: Path) -> Dict[str, int]:
    counts: Dict[str, int] = {}
    for rel in LINE_COUNT_DOCS:
        path = root_dir / rel
        if path.is_file():
            try:
                counts[rel] = len(path.read_text(encoding="utf-8").splitlines())
            except (OSError, UnicodeDecodeError):
                continue
    return counts


def collect_doc_facts(root_dir: Path) -> DocFacts:
    """레포 실측 사실을 수집합니다."""
    root_dir = Path(root_dir)
    pose_total, pose_active, pose_deprecated = _collect_pose_counts(root_dir)
    return DocFacts(
        option_count=count_generation_options(root_dir),
        active_scripts=_collect_active_scripts(root_dir),
        active_skills=_collect_active_skills(root_dir),
        pose_total=pose_total,
        pose_active=pose_active,
        pose_deprecated=pose_deprecated,
        doc_line_counts=_collect_doc_line_counts(root_dir),
    )
