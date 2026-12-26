"""오프라인 단위 테스트: scripts/delegate_claude.py 격리·diff 검증·락·한도 공유."""
from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))

import ask_claude  # noqa: E402
import delegate_claude  # noqa: E402
from claude_bridge.common import acquire_quota  # noqa: E402


def _make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "plepa_engine").mkdir(parents=True)
    (repo / "plepa_engine" / "mod.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "data").mkdir()
    (repo / "data" / "secret.json").write_text("{}", encoding="utf-8")
    delegate_claude._git(repo, ["init", "-q"])
    delegate_claude._git(repo, ["add", "-A"])
    env = delegate_claude._isolated_git_env()
    delegate_claude._git(repo, ["commit", "-q", "-m", "init"], env=env)
    return repo


def _req(**over):
    base = {
        "id": "del-01",
        "goal": "VALUE를 2로 변경",
        "files": ["plepa_engine/mod.py"],
        "write_files": ["plepa_engine/mod.py"],
        "test_files": [],
        "constraints": ["최소 변경"],
        "content_note": "순수 단위 테스트",
    }
    base.update(over)
    return base


def test_validate_delegate_request_blocks_unsafe_paths():
    with pytest.raises(ValueError):
        delegate_claude.validate_delegate_request(_req(write_files=["data/secret.json"], files=["data/secret.json"]))
    with pytest.raises(ValueError):
        delegate_claude.validate_delegate_request(_req(write_files=["../evil.py"], files=["../evil.py"]))
    with pytest.raises(ValueError):
        delegate_claude.validate_delegate_request(_req(id="../escape"))


def test_extract_and_validate_patch_allows_only_whitelisted_writes(tmp_path: Path):
    stage = tmp_path / "stage"
    (stage / "plepa_engine").mkdir(parents=True)
    (stage / "plepa_engine" / "mod.py").write_text("VALUE = 1\n", encoding="utf-8")
    base = delegate_claude.init_isolated_git(stage)

    (stage / "plepa_engine" / "mod.py").write_text("VALUE = 2\n", encoding="utf-8")
    patch_text, touched = delegate_claude.extract_and_validate_patch(stage, base, ["plepa_engine/mod.py"])
    assert touched == ["plepa_engine/mod.py"]
    assert "+VALUE = 2" in patch_text

    (stage / "plepa_engine" / "extra.py").write_text("X = 1\n", encoding="utf-8")
    with pytest.raises(ValueError, match="write_files"):
        delegate_claude.extract_and_validate_patch(stage, base, ["plepa_engine/mod.py"])


def test_extract_patch_blocks_symlink_and_binary(tmp_path: Path):
    stage = tmp_path / "stage"
    stage.mkdir()
    base = delegate_claude.init_isolated_git(stage)
    fake_symlink_diff = "diff --git a/a.py b/a.py\nnew file mode 120000\n--- /dev/null\n+++ b/a.py\n"
    fake_proc = MagicMock(returncode=0, stdout=fake_symlink_diff, stderr="")
    with patch.object(delegate_claude, "_git", return_value=fake_proc):
        with pytest.raises(ValueError, match="심볼릭 링크"):
            delegate_claude.extract_and_validate_patch(stage, base, ["a.py"])


def test_run_delegate_keeps_main_repo_clean_and_writes_patch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    repo = _make_repo(tmp_path)
    handoff = tmp_path / "handoff"
    req_path = tmp_path / "req.json"
    req_path.write_text(json.dumps(_req(), ensure_ascii=False), encoding="utf-8")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("ANTHROPIC_BASE_URL", raising=False)

    import subprocess as _sp
    orig_run = _sp.run

    def _fake_claude(cmd, **kwargs):
        if cmd[0] == "git":
            return orig_run(cmd, **kwargs)
        assert "--restricted" in cmd
        assert "Read,Edit,Write,Grep,Glob" in cmd
        assert "Bash" not in " ".join(cmd)
        assert "--bare" not in cmd
        stage = Path(kwargs["cwd"])
        (stage / "plepa_engine" / "mod.py").write_text("VALUE = 2\n", encoding="utf-8")
        out = json.dumps({"result": "수정 완료", "total_cost_usd": 0.12, "num_turns": 2}).encode("utf-8")
        return MagicMock(returncode=0, stdout=out, stderr=b"")

    before_st, before_hd = delegate_claude._snapshot_main_repo(repo)
    with patch.object(delegate_claude, "find_claude_exe", return_value="claude.exe"), patch("subprocess.run", side_effect=_fake_claude):
        res = delegate_claude.run_delegate(req_path, repo_root=repo, handoff_root=handoff)
    after_st, after_hd = delegate_claude._snapshot_main_repo(repo)

    assert before_st == after_st and before_hd == after_hd
    assert (repo / "plepa_engine" / "mod.py").read_text(encoding="utf-8") == "VALUE = 1\n"
    assert res["summary"]["touched_files"] == ["plepa_engine/mod.py"]
    assert res["usage"]["main_repo_clean"] is True
    assert "+VALUE = 2" in (handoff / "del-01" / "patch.diff").read_text(encoding="utf-8")


def test_quota_shared_between_ask_and_delegate(tmp_path: Path):
    handoff = tmp_path / "handoff"
    acquire_quota(handoff, "ask-1", kind="ask", max_calls=2, max_usd=5.0)
    acquire_quota(handoff, "del-1", kind="delegate", max_calls=2, max_usd=5.0)
    with pytest.raises(RuntimeError, match="일일 한도 초과"):
        ask_claude.check_daily_limits(handoff, max_calls=2, max_usd=5.0)
    with pytest.raises(RuntimeError, match="일일 한도 초과"):
        acquire_quota(handoff, "del-2", kind="delegate", max_calls=2, max_usd=5.0)


def test_billing_env_extended_blocks_base_url(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("ANTHROPIC_BASE_URL", "https://proxy.example.com")
    with pytest.raises(RuntimeError, match="ANTHROPIC_BASE_URL"):
        delegate_claude.ensure_subscription_env()


def test_default_daily_limits_doubled(tmp_path: Path):
    from claude_bridge.common import DEFAULT_MAX_DAILY_CALLS, DEFAULT_MAX_DAILY_USD

    assert DEFAULT_MAX_DAILY_CALLS == 20
    assert DEFAULT_MAX_DAILY_USD == 6.0
    assert delegate_claude.DEFAULT_MAX_DAILY_CALLS == 20
    assert ask_claude.DEFAULT_MAX_DAILY_CALLS == 20
    assert ask_claude.DEFAULT_MAX_DAILY_USD == 6.0
