"""오프라인 단위 테스트: scripts/ask_claude.py 경로 차단·격리·근거 검증·한도·과금 변수 중단."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import ask_claude  # noqa: E402


def _make_req(**overrides):
    base = {
        "id": "unit-01",
        "type": "diagnose",
        "question": "원인을 분석해 달라",
        "commit": "abc1234",
        "files": ["plepa_engine/sample.py:1-2"],
        "facts": [{"value": "1/2", "source": "test"}],
        "hypotheses": [],
        "tried": [],
        "constraints": ["200줄 이하"],
        "content_note": "순수 기술 테스트",
    }
    base.update(overrides)
    return base


def _seed_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    (repo / "plepa_engine").mkdir(parents=True)
    (repo / "plepa_engine" / "sample.py").write_text("line1\nline2\nline3\n", encoding="utf-8")
    (repo / "data").mkdir()
    (repo / "data" / "pose_sets.json").write_text("{}", encoding="utf-8")
    (repo / "projects" / "trio_love").mkdir(parents=True)
    (repo / "projects" / "trio_love" / "a.py").write_text("x=1\n", encoding="utf-8")
    (repo / "plepa_engine" / "img.webp").write_bytes(b"RIFF")
    (repo / "plepa_engine" / "remote_token.txt").write_text("dummy", encoding="utf-8")
    for name in (".plepa_state/access_token.txt", "legacy/old.py", "set_origin/a.py"):
        (repo / name).parent.mkdir()
        (repo / name).write_text("dummy", encoding="utf-8")
    return repo


@pytest.mark.parametrize(
    "bad_file",
    [
        "../secret.py",
        "C:/Users/rbsgh/plepa/plepa_engine/sample.py",
        "data/pose_sets.json",
        "projects/trio_love/a.py",
        "plepa_engine/img.webp",
        "plepa_engine/missing.py",
        ".plepa_state/access_token.txt",
        "plepa_engine/remote_token.txt",
        "legacy/old.py",
        "set_origin/a.py",
        "data./pose_sets.json",
        "plepa_engine/sample.py:x.py",
    ],
)
def test_validate_and_stage_blocks_unsafe_paths(tmp_path: Path, bad_file: str):
    repo = _seed_repo(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    with pytest.raises(ValueError):
        ask_claude.validate_and_stage_files(_make_req(files=[bad_file]), repo, stage)


def test_validate_and_stage_blocks_symlink(tmp_path: Path):
    repo = _seed_repo(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    link = repo / "plepa_engine" / "link.py"
    try:
        os.symlink(repo / "data" / "pose_sets.json", link)
    except OSError:
        pytest.skip("Windows 심볼릭 링크 생성 권한 없음")
    with pytest.raises(ValueError):
        ask_claude.validate_and_stage_files(_make_req(files=["plepa_engine/link.py"]), repo, stage)


def test_validate_request_limits():
    with pytest.raises(ValueError):
        ask_claude.validate_request(_make_req(files=[f"a{i}.py" for i in range(9)]))
    with pytest.raises(ValueError):
        req = _make_req(question="x" * 100)
        ask_claude.validate_request(req, raw_text="x" * 6001)


def test_staging_copies_only_allowed_files(tmp_path: Path):
    repo = _seed_repo(tmp_path)
    stage = tmp_path / "stage"
    stage.mkdir()
    staged = ask_claude.validate_and_stage_files(_make_req(), repo, stage)
    assert staged == ["plepa_engine/sample.py"]
    assert (stage / "plepa_engine" / "sample.py").is_file()
    assert not (stage / "data").exists()
    assert not (stage / "projects").exists()
    assert not stage.resolve().is_relative_to(repo.resolve())


def test_verify_evidence_demotes_missing_or_out_of_range(tmp_path: Path):
    stage = tmp_path / "stage"
    (stage / "plepa_engine").mkdir(parents=True)
    (stage / "plepa_engine" / "a.py").write_text("l1\nl2\nl3\n", encoding="utf-8")
    resp = {
        "code_verified": [
            {"claim": "유효 근거", "evidence": "plepa_engine/a.py:1-3"},
            {"claim": "없는 파일", "evidence": "plepa_engine/nope.py:1"},
            {"claim": "줄 초과", "evidence": "plepa_engine/a.py:2-99"},
        ],
        "inferred": [],
    }
    demoted = ask_claude.verify_evidence(resp, stage)
    assert demoted == 2
    assert len(resp["code_verified"]) == 1
    assert resp["code_verified"][0]["claim"] == "유효 근거"
    assert len(resp["inferred"]) == 2
    assert all(x["confidence"] == "low" for x in resp["inferred"])


def test_daily_limits_blocks_when_exceeded(tmp_path: Path):
    h_root = tmp_path / "handoff"
    rec = h_root / "old-1"
    rec.mkdir(parents=True)
    today = datetime.now().isoformat(timespec="seconds")
    (rec / "usage.json").write_text(json.dumps({"timestamp": today, "total_cost_usd": 3.5}), encoding="utf-8")
    with pytest.raises(RuntimeError):
        ask_claude.check_daily_limits(h_root, max_calls=10, max_usd=3.0)


@pytest.fixture(autouse=True)
def _clean_billing_env(monkeypatch: pytest.MonkeyPatch):
    for key in ask_claude.BILLING_ENV_KEYS:
        monkeypatch.delenv(key, raising=False)


def _structured(**overrides):
    base = {
        "status": "answered", "conclusion": "테스트 결론",
        "code_verified": [{"claim": "실존", "evidence": "plepa_engine/sample.py:1-2"}],
        "inferred": [], "actions": [], "acceptance": ["통과"], "stop_if": [], "need_info": [], "not_verified": [],
    }
    return {**base, **overrides}


def _run(tmp_path: Path, envelope, *, returncode: int = 0, req=None, side_effect=None):
    repo = tmp_path / "repo"
    if not repo.exists():
        _seed_repo(tmp_path)
    req_path = tmp_path / "req.json"
    req_path.write_text(json.dumps(req or _make_req(), ensure_ascii=False), encoding="utf-8")
    proc = MagicMock(returncode=returncode, stderr=b"", stdout=json.dumps(envelope).encode("utf-8"))
    with patch.object(ask_claude, "find_claude_exe", return_value="claude.exe"), patch(
        "subprocess.run", side_effect=side_effect, return_value=proc
    ) as run:
        try:
            return ask_claude.run_claude(req_path, repo_root=repo, handoff_root=tmp_path / "handoff"), run
        except Exception as exc:
            return exc, run


def _usage(tmp_path: Path):
    return json.loads((tmp_path / "handoff" / "unit-01" / "usage.json").read_text(encoding="utf-8"))


def test_run_claude_isolated_command_and_records(tmp_path: Path):
    res, run = _run(tmp_path, {"structured_output": _structured(), "total_cost_usd": 0.01, "num_turns": 1, "session_id": "s-1"})
    cmd, kwargs = run.call_args.args[0], run.call_args.kwargs
    assert "--restricted" in cmd and "--strict-mcp-config" in cmd and "--bare" not in cmd
    assert cmd[cmd.index("--tools") + 1] == "Read,Grep,Glob"
    assert not Path(kwargs["cwd"]).resolve().is_relative_to((tmp_path / "repo").resolve())
    assert res["usage"]["state"] == "done" and res["usage"]["session_id"] == "s-1"
    assert res["usage"]["demoted_evidence_count"] == 0
    for name in ("request.json", "raw_cli_output.json", "response.json", "usage.json"):
        assert (tmp_path / "handoff" / "unit-01" / name).is_file()


@pytest.mark.parametrize("key", ["ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN"])
def test_billing_env_stops_before_any_call(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str):
    monkeypatch.setenv(key, "dummy-value")
    err, run = _run(tmp_path, {"structured_output": _structured()})
    assert isinstance(err, RuntimeError) and key in str(err)
    assert "dummy-value" not in str(err)
    run.assert_not_called()
    assert not (tmp_path / "handoff").exists()


@pytest.mark.parametrize(
    "evidence, ok",
    [
        ("plepa_engine/a.py:1, plepa_engine/a.py:2-3", True),
        ("plepa_engine/a.py:1, 2-3", True),
        ("plepa_engine/a.py:1; plepa_engine/b.py:1", True),
        ("plepa_engine/a.py:1, plepa_engine/nope.py:1", False),
        ("plepa_engine/a.py:1, 2-99", False),
        ("plepa_engine/a.py", False),
        ("", False),
    ],
)
def test_verify_evidence_multiple_refs(tmp_path: Path, evidence: str, ok: bool):
    (tmp_path / "plepa_engine").mkdir()
    (tmp_path / "plepa_engine" / "a.py").write_text("l1\nl2\nl3\n", encoding="utf-8")
    (tmp_path / "plepa_engine" / "b.py").write_text("l1\n", encoding="utf-8")
    resp = {"code_verified": [{"claim": "c", "evidence": evidence}], "inferred": []}
    assert ask_claude.verify_evidence(resp, tmp_path) == (0 if ok else 1)
    assert len(resp["code_verified"]) == (1 if ok else 0)


def test_raw_output_keeps_original_when_demoted(tmp_path: Path):
    bad = _structured(code_verified=[{"claim": "c", "evidence": "plepa_engine/nope.py:1"}])
    res, _ = _run(tmp_path, {"structured_output": bad})
    assert res["response"]["code_verified"] == []
    raw = json.loads((tmp_path / "handoff" / "unit-01" / "raw_cli_output.json").read_text(encoding="utf-8"))
    assert raw["structured_output"] == bad


@pytest.mark.parametrize("bad_id", ["..", ".", "a.", "../x", ""])
def test_request_id_cannot_escape_handoff(bad_id: str):
    with pytest.raises(ValueError):
        ask_claude.validate_request(_make_req(id=bad_id))


def test_external_root_cannot_overlap_repo(tmp_path: Path):
    repo = _seed_repo(tmp_path)
    for root in (repo / "data", repo, tmp_path):
        with pytest.raises(ValueError):
            ask_claude.validate_and_stage_files(_make_req(files=["external/pose_sets.json"]), repo, tmp_path / "s", [root])


@pytest.mark.parametrize(
    "envelope, returncode",
    [
        ({"is_error": True, "subtype": "success", "result": "limit", "total_cost_usd": 0.2}, 0),
        ({"is_error": True, "subtype": "error_max_budget_usd", "total_cost_usd": 0.2}, 1),
        ({"structured_output": {"status": "answered"}, "total_cost_usd": 0.2}, 0),
    ],
)
def test_failed_call_is_recorded_and_counted(tmp_path: Path, envelope, returncode: int):
    err, _ = _run(tmp_path, envelope, returncode=returncode)
    assert isinstance(err, (RuntimeError, ValueError))
    assert _usage(tmp_path)["state"] == "failed"
    assert not (tmp_path / "handoff" / "unit-01" / "response.json").exists()
    assert ask_claude.check_daily_limits(tmp_path / "handoff") == (1, 0.2)


def test_timeout_is_counted_and_id_not_reusable(tmp_path: Path):
    err, _ = _run(tmp_path, {}, side_effect=subprocess.TimeoutExpired("claude", 1))
    assert isinstance(err, subprocess.TimeoutExpired)
    assert _usage(tmp_path)["error"] == "TimeoutExpired"
    err, run = _run(tmp_path, {"structured_output": _structured()})
    assert isinstance(err, ValueError)
    run.assert_not_called()


def test_deny_settings_follow_repo_location(tmp_path: Path):
    deny = json.loads(ask_claude.build_deny_settings(tmp_path))["permissions"]["deny"]
    assert deny and all(rule.startswith("Read(//") and "{REPO}" not in rule and ":" not in rule for rule in deny)
    assert any(rule.endswith("/.plepa_state/**)") for rule in deny)
