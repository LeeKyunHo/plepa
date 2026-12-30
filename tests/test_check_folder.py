"""폴더별 값(folder.env)과 복사 점검 도구(check_folder.py) 테스트."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from plepa_engine import folder_env
from scripts import check_folder, install_git_hooks


def _env(root: Path, name: str, port: int, python: str = "") -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "folder.env").write_text(f"# 설명\nPLEPA_FOLDER={name}\nPLEPA_PORT={port}\nPLEPA_PYTHON={python}\n", encoding="utf-8")
    (root / "plepa_engine").mkdir(exist_ok=True)
    return root


def test_folder_values_fall_back_to_original_folder(tmp_path):
    assert folder_env.read_folder_env(tmp_path)["PLEPA_FOLDER"] == "plepa"
    assert folder_env.folder_port(tmp_path) == 8080


@pytest.mark.parametrize("port", ["abc", "80", "70000"])
def test_bad_port_is_refused(tmp_path, port):
    (tmp_path / "folder.env").write_text(f"PLEPA_PORT={port}\n", encoding="utf-8")
    with pytest.raises(ValueError):
        folder_env.folder_port(tmp_path)


def test_python_prefers_own_venv_then_declared(tmp_path):
    declared = tmp_path / "other" / "python.exe"
    declared.parent.mkdir()
    declared.touch()
    root = _env(tmp_path / "copy", "copy", 8100, r"..\other\python.exe")
    assert folder_env.folder_python(root) == declared.resolve()
    own = root / ".venv" / "Scripts" / "python.exe"
    own.parent.mkdir(parents=True)
    own.touch()
    assert folder_env.folder_python(root) == own.resolve()


def test_copy_with_same_name_and_port_is_reported(tmp_path):
    _env(tmp_path / "a", "same", 8090)
    copy = _env(tmp_path / "b", "same", 8090)
    state, _, details = check_folder.check_identity(copy)
    assert state == check_folder.BAD and len(details) == 2
    _env(copy, "b", 8100)
    assert check_folder.check_identity(copy)[0] == check_folder.OK


def test_missing_python_is_reported(tmp_path):
    assert check_folder.check_python(_env(tmp_path, "x", 8100, r"..\none\python.exe"))[0] == check_folder.BAD


def test_broken_and_absolute_links_are_found(tmp_path):
    (tmp_path / "a.md").write_text(
        "[있음](b.md) [없음](c.md) [절대](file:///c:/x/y.md) [웹](https://a.b/c.md) [말](호출명) `[코드](d.md)`", encoding="utf-8"
    )
    (tmp_path / "b.md").touch()
    assert check_folder.broken_links(tmp_path, ["a.md", "b.md"]) == ["a.md: c.md", "a.md: 절대 경로 file:///c:/x/y.md"]


def test_git_hook_path_works_inside_worktree():
    path = install_git_hooks._resolve_hook_path()
    common = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"], cwd=check_folder.ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    assert path == (check_folder.ROOT / common).resolve() / "hooks" / "post-commit"


def test_this_folder_has_no_broken_links():
    assert check_folder.broken_links(check_folder.ROOT, check_folder.tracked_files(check_folder.ROOT)) == []
