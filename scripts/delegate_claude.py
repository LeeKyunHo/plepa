"""격리 스테이징 기반 Claude Code 코드 구축 위임 브리지 (patch.diff 산출 전용, 메인 트리 비오염)."""
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from claude_bridge.common import (  # noqa: E402
    BRIDGE_DIR,
    DEFAULT_MAX_DAILY_CALLS,
    DEFAULT_MAX_DAILY_USD,
    ID_RE,
    REPO_ROOT,
    acquire_quota,
    atomic_write_json,
    atomic_write_text,
    build_deny_settings_from_file,
    check_safe_rel_path,
    ensure_subscription_env,
    find_claude_exe,
    load_envelope,
    validate_and_stage_files,
)

DELEGATE_DENY_PATH = BRIDGE_DIR / "delegate_deny_settings.json"
REQUIRED_KEYS = {"id", "goal", "files", "write_files", "constraints", "content_note"}
MAX_REQUEST_CHARS, MAX_FILES, DEFAULT_MAX_PATCH_KB = 8000, 12, 200
DIFF_PATH_RE = re.compile(r"^(?:--- a/|\+\+\+ b/|rename from |rename to |copy from |copy to )(.+)$")
DIFF_GIT_RE = re.compile(r"^diff --git a/(.+?) b/(.+)$")


def _isolated_git_env() -> Dict[str, str]:
    env = ensure_subscription_env()
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "bridge", "GIT_AUTHOR_EMAIL": "b@local", "GIT_COMMITTER_NAME": "bridge", "GIT_COMMITTER_EMAIL": "b@local"})
    return env


def _git(cwd: Path, args: List[str], env: Optional[Dict[str, str]] = None) -> subprocess.CompletedProcess:
    cmd = ["git", "-c", "core.hooksPath=NUL", "-c", "core.autocrlf=false"] + args
    return subprocess.run(cmd, cwd=str(cwd), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)


def validate_delegate_request(req: Dict[str, Any], raw_text: Optional[str] = None) -> None:
    text = raw_text if raw_text is not None else json.dumps(req, ensure_ascii=False)
    if len(text) > MAX_REQUEST_CHARS:
        raise ValueError(f"요청 길이 초과: {len(text)} > {MAX_REQUEST_CHARS}")
    if missing := (REQUIRED_KEYS - set(req.keys())):
        raise ValueError(f"필수 필드 누락: {sorted(missing)}")
    if not ID_RE.match(str(req["id"])):
        raise ValueError(f"유효하지 않은 id: {req['id']}")
    files = req.get("files")
    writes = req.get("write_files")
    if not isinstance(files, list) or not isinstance(writes, list) or len(files) > MAX_FILES or not writes:
        raise ValueError(f"files(<= {MAX_FILES}) 또는 write_files(>=1) 검증 실패")
    for p in files + writes:
        check_safe_rel_path(p)
    file_set = {Path(p).as_posix() for p in files}
    for w in writes:
        wp = Path(w).as_posix()
        if wp not in file_set and not req.get("allow_new_files", True):
            raise ValueError(f"write_files는 files에 포함되거나 allow_new_files=true여야 합니다: {wp}")


def _snapshot_main_repo(repo_root: Path) -> Tuple[str, str]:
    st = _git(repo_root, ["status", "--porcelain"]).stdout
    hd = _git(repo_root, ["rev-parse", "HEAD"]).stdout.strip()
    return st, hd


def init_isolated_git(stage_dir: Path) -> str:
    env = _isolated_git_env()
    for cmd in (["init", "-q"], ["add", "-A"], ["commit", "-q", "--allow-empty", "-m", "base"]):
        p = _git(stage_dir, cmd, env=env)
        if p.returncode != 0:
            raise RuntimeError(f"격리 git 초기화 실패({cmd}): {p.stderr[:200]}")
    return _git(stage_dir, ["rev-parse", "HEAD"], env=env).stdout.strip()


def extract_and_validate_patch(
    stage_dir: Path,
    base_commit: str,
    allowed_writes: List[str],
    *,
    max_patch_kb: int = DEFAULT_MAX_PATCH_KB,
) -> Tuple[str, List[str]]:
    env = _isolated_git_env()
    _git(stage_dir, ["add", "-A"], env=env)
    diff_proc = _git(stage_dir, ["diff", "--cached", "--no-renames", base_commit], env=env)
    if diff_proc.returncode != 0:
        raise RuntimeError(f"diff 추출 실패: {diff_proc.stderr[:200]}")
    patch_text = diff_proc.stdout
    if len(patch_text.encode("utf-8")) > max_patch_kb * 1024:
        raise ValueError(f"patch 크기 초과: {len(patch_text.encode('utf-8'))} > {max_patch_kb * 1024} bytes")
    if "GIT binary patch" in patch_text or re.search(r"^(?:new|deleted) file mode 120000$", patch_text, re.MULTILINE):
        raise ValueError("바이너리 또는 심볼릭 링크 변경 diff는 거부됩니다.")

    allowed_set = {Path(w).as_posix() for w in allowed_writes}
    touched: set[str] = set()
    for line in patch_text.splitlines():
        if m := DIFF_GIT_RE.match(line):
            for grp in (m.group(1), m.group(2)):
                rel = check_safe_rel_path(grp).as_posix()
                touched.add(rel)
        elif m := DIFF_PATH_RE.match(line):
            raw_p = m.group(1).strip()
            if raw_p == "/dev/null":
                continue
            rel = check_safe_rel_path(raw_p).as_posix()
            touched.add(rel)
    disallowed = sorted(touched - allowed_set)
    if disallowed:
        raise ValueError(f"허용된 write_files 밖 파일 변경 감지: {disallowed}")
    return patch_text, sorted(touched)


def build_delegate_command(repo_root: Path, max_budget_usd: float) -> List[str]:
    return [
        find_claude_exe(), "-p", "--restricted", "--strict-mcp-config", "--disable-slash-commands",
        "--tools", "Read,Edit,Write,Grep,Glob", "--permission-mode", "acceptEdits",
        "--settings", build_deny_settings_from_file(DELEGATE_DENY_PATH, repo_root),
        "--output-format", "json", "--max-budget-usd", f"{max_budget_usd:.2f}",
    ]


def _build_delegate_prompt(req: Dict[str, Any], staged: List[str]) -> str:
    return (
        "당신은 격리된 임시 코드 폴더에서 작업하는 기술 구축 담당자입니다. "
        "쉘(Bash)은 비활성화돼 있습니다. 현재 작업 폴더 안의 허용된 파일만 Read/Edit/Write로 수정하세요.\n"
        f"- 스테이징된 파일: {staged}\n"
        f"- 수정/생성 허용 파일(write_files): {req['write_files']}\n"
        f"- 절대 금지: 작업 폴더 밖 경로 접근, write_files 외 파일 생성/수정/삭제, 심볼릭 링크/바이너리 작성.\n"
        f"- 작업 목표: {req['goal']}\n"
        f"- 제약: {req['constraints']}\n"
        f"- 참고 사실: {req.get('facts', [])}\n"
        f"- 콘텐츠 성격: {req['content_note']}\n"
        "완료 후 수정 요약과 주의사항을 간결한 텍스트로 답하세요."
    )


def _run_opt_in_pytest(stage_dir: Path, test_files: List[str], timeout_sec: int = 180) -> Dict[str, Any]:
    safe_tests = [check_safe_rel_path(t).as_posix() for t in test_files]
    env = ensure_subscription_env()
    env.update({"PYTHONPATH": str(stage_dir), "PYTHONDONTWRITEBYTECODE": "1"})
    cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q"] + safe_tests
    proc = subprocess.run(cmd, cwd=str(stage_dir), env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout_sec)
    return {"returncode": proc.returncode, "tests": safe_tests, "stdout": proc.stdout[-4000:], "stderr": proc.stderr[-2000:]}


def run_delegate(
    req_path: Path,
    *,
    repo_root: Path = REPO_ROOT,
    handoff_root: Optional[Path] = None,
    max_budget_usd: float = 0.50,
    timeout_sec: int = 600,
    max_daily_calls: int = DEFAULT_MAX_DAILY_CALLS,
    max_daily_usd: float = DEFAULT_MAX_DAILY_USD,
    run_tests: bool = False,
) -> Dict[str, Any]:
    env = ensure_subscription_env()
    raw_text = req_path.read_text(encoding="utf-8")
    req = json.loads(raw_text)
    validate_delegate_request(req, raw_text)
    h_root = handoff_root or (repo_root / "handoff")
    out_dir = h_root / req["id"]
    before_status, before_head = _snapshot_main_repo(repo_root)
    existing_inputs = [p for p in req["files"] if (repo_root / p).is_file()]
    max_patch_kb = int(req.get("max_patch_kb", DEFAULT_MAX_PATCH_KB))

    with tempfile.TemporaryDirectory(prefix="plepa_claude_del_") as tmp_dir:
        stage_dir = Path(tmp_dir)
        staged = validate_and_stage_files(existing_inputs, repo_root, stage_dir)
        base_commit = init_isolated_git(stage_dir)
        usage = acquire_quota(h_root, req["id"], kind="delegate", max_calls=max_daily_calls, max_usd=max_daily_usd, staged_files=staged)
        atomic_write_json(out_dir / "request.json", req)
        cmd = build_delegate_command(repo_root, max_budget_usd)
        t0, stdout, envelope = time.time(), "", {}
        try:
            proc = subprocess.run(cmd, input=_build_delegate_prompt(req, staged).encode("utf-8"), cwd=str(stage_dir), env=env, capture_output=True, timeout=timeout_sec)
            stdout = proc.stdout.decode("utf-8", "replace")
            envelope = load_envelope(stdout)
            if proc.returncode != 0 or envelope.get("is_error"):
                detail = envelope.get("result") or envelope.get("subtype") or proc.stderr.decode("utf-8", "replace")
                raise RuntimeError(f"claude.exe 실패(rc={proc.returncode}): {str(detail)[:400]}")
            patch_text, touched = extract_and_validate_patch(stage_dir, base_commit, req["write_files"], max_patch_kb=max_patch_kb)
            after_status, after_head = _snapshot_main_repo(repo_root)
            if after_status != before_status or after_head != before_head:
                raise RuntimeError("보안 위반: 메인 저장소 상태가 위임 실행 중 변경되었습니다.")
            atomic_write_text(out_dir / "patch.diff", patch_text)
            test_res = _run_opt_in_pytest(stage_dir, req.get("test_files", [])) if (run_tests and req.get("test_files")) else None
            if test_res is not None:
                atomic_write_json(out_dir / "test_result.json", test_res)
            summary = {"result": envelope.get("result", ""), "touched_files": touched, "test_result": test_res}
            atomic_write_json(out_dir / "result.json", summary)
            usage.update(state="done", touched_files=touched, main_repo_clean=True)
        except Exception as exc:
            usage.update(state="failed", error=type(exc).__name__ if isinstance(exc, subprocess.TimeoutExpired) else f"{type(exc).__name__}: {str(exc)[:400]}")
            raise
        finally:
            usage.update({k: envelope.get(k) for k in ("total_cost_usd", "usage", "num_turns", "session_id")})
            usage["duration_sec"] = round(time.time() - t0, 2)
            atomic_write_json(out_dir / "raw_cli_output.json", envelope or {"unparsed_stdout": stdout[:4000]})
            atomic_write_json(out_dir / "usage.json", usage)
    return {"out_dir": str(out_dir), "summary": summary, "usage": usage}


def main() -> None:
    ap = argparse.ArgumentParser(description="Claude Code isolated build delegation bridge")
    ap.add_argument("request_json", type=Path)
    ap.add_argument("--max-budget-usd", type=float, default=0.50)
    ap.add_argument("--max-daily-calls", type=int, default=DEFAULT_MAX_DAILY_CALLS)
    ap.add_argument("--max-daily-usd", type=float, default=DEFAULT_MAX_DAILY_USD)
    ap.add_argument("--timeout", type=int, default=600)
    ap.add_argument("--run-tests", action="store_true", help="옵트인: 격리 폴더에서 test_files pytest 1회 실행")
    args = ap.parse_args()
    try:
        res = run_delegate(
            args.request_json,
            max_budget_usd=args.max_budget_usd,
            timeout_sec=args.timeout,
            max_daily_calls=args.max_daily_calls,
            max_daily_usd=args.max_daily_usd,
            run_tests=args.run_tests,
        )
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        reason = f"{args.timeout}초 초과" if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
        raise SystemExit(f"[delegate_claude] 중단: {reason}")
    print(json.dumps({"out_dir": res["out_dir"], "touched_files": res["summary"]["touched_files"], "usage": res["usage"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
