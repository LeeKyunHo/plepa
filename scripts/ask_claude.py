"""경량 Claude Code 읽기 전용 브리지 래퍼 (물리 격리 스테이징 + 근거 실존 검증)."""
from __future__ import annotations

import argparse
import json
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

from claude_bridge.common import (  # noqa: E402, F401
    ALLOWED_EXTS,
    BILLING_ENV_KEYS,
    BLOCKED_SEGMENTS,
    BRIDGE_DIR,
    DEFAULT_MAX_DAILY_CALLS,
    DEFAULT_MAX_DAILY_USD,
    ID_RE,
    LINE_SUFFIX_RE,
    REPO_ROOT,
    SECRET_NAME_RE,
    acquire_quota,
    atomic_write_json as _atomic_write_json,
    build_deny_settings_from_file,
    check_daily_limits,
    check_safe_rel_path as _check_safe_rel_path,
    ensure_subscription_env,
    find_claude_exe,
    has_blocked_part as _has_blocked_part,
    load_envelope as _load_envelope,
    parse_structured_response,
    strip_line_suffix as _strip_line_suffix,
    validate_and_stage_files as _common_stage,
)

RESPONSE_SCHEMA_PATH = BRIDGE_DIR / "response.schema.json"
DENY_SETTINGS_PATH = BRIDGE_DIR / "deny_settings.json"
REQUIRED_REQ_KEYS = {"id", "type", "question", "commit", "files", "facts", "hypotheses", "tried", "constraints", "content_note"}
REQ_TYPES = {"diagnose", "design", "review", "interpret"}
RESP_STATUSES = {"answered", "need_info", "out_of_scope"}
MAX_REQUEST_CHARS, MAX_FILES = 6000, 8


def build_deny_settings(repo_root: Path) -> str:
    return build_deny_settings_from_file(DENY_SETTINGS_PATH, repo_root)


def validate_request(req: Dict[str, Any], raw_text: Optional[str] = None) -> None:
    text = raw_text if raw_text is not None else json.dumps(req, ensure_ascii=False)
    if len(text) > MAX_REQUEST_CHARS:
        raise ValueError(f"요청 길이 초과: {len(text)} > {MAX_REQUEST_CHARS}")
    if missing := (REQUIRED_REQ_KEYS - set(req.keys())):
        raise ValueError(f"필수 필드 누락: {sorted(missing)}")
    if req["type"] not in REQ_TYPES or not isinstance(req["files"], list) or len(req["files"]) > MAX_FILES:
        raise ValueError("type 또는 files(<=8) 검증 실패")
    if not ID_RE.match(str(req["id"])):
        raise ValueError(f"유효하지 않은 id: {req['id']}")


def validate_and_stage_files(
    req: Dict[str, Any], repo_root: Path, stage_dir: Path, extra_roots: Optional[List[Path]] = None,
) -> List[str]:
    return _common_stage(req["files"], repo_root, stage_dir, extra_roots)


def _split_evidence(evidence: str) -> List[str]:
    refs, last_path = [], ""
    for part in (x.strip().strip("`") for x in re.split(r"[,;\n]", evidence)):
        if not part:
            continue
        if re.fullmatch(r"\d+(?:-\d+)?", part) and last_path:
            part = f"{last_path}:{part}"
        last_path = _strip_line_suffix(part)[0]
        refs.append(part)
    return refs


def _evidence_exists(ref: str, stage_dir: Path) -> bool:
    rel_str, start, end = _strip_line_suffix(ref)
    try:
        fp = (stage_dir / _check_safe_rel_path(rel_str)).resolve()
    except ValueError:
        return False
    if start is None or end is None or not fp.is_relative_to(stage_dir.resolve()) or not fp.is_file():
        return False
    return 1 <= start <= end <= len(fp.read_text(encoding="utf-8", errors="replace").splitlines())


def verify_evidence(resp: Dict[str, Any], stage_dir: Path) -> int:
    kept, demoted = [], 0
    for item in resp.get("code_verified", []):
        ev = str(item.get("evidence", "")).strip()
        refs = _split_evidence(ev)
        bad = [r for r in refs if not _evidence_exists(r, stage_dir)]
        if refs and not bad:
            kept.append(item)
        else:
            demoted += 1
            resp.setdefault("inferred", []).append({
                "claim": item.get("claim", ""),
                "confidence": "low",
                "how_to_check": f"evidence 미존재/범위초과로 자동 강등: {', '.join(bad) or '(빈 근거)'} (원문: {ev})",
            })
    resp["code_verified"] = kept
    return demoted


def _parse_cli_response(stdout_text: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    return parse_structured_response(stdout_text, RESPONSE_SCHEMA_PATH, RESP_STATUSES)


def _build_prompt(req: Dict[str, Any], staged: List[str]) -> str:
    return (
        "당신은 읽기 전용 코드 분석·설계 조언가입니다. 현재 작업 폴더에 스테이징된 파일만 읽고 지정된 JSON 스키마로만 답하세요. "
        "파일이 없으면 status='out_of_scope'로 보고하고, code_verified.evidence는 '상대경로:줄' 또는 '상대경로:시작-끝'으로 기재하고, 여러 곳이면 쉼표로 구분하세요.\n\n"
        f"스테이징된 파일: {staged}\n요청 JSON:\n{json.dumps(req, ensure_ascii=False, indent=2)}"
    )


def build_command(repo_root: Path, max_budget_usd: float) -> List[str]:
    schema_str = json.dumps(json.loads(RESPONSE_SCHEMA_PATH.read_text(encoding="utf-8")), ensure_ascii=False)
    return [
        find_claude_exe(), "-p", "--restricted", "--strict-mcp-config", "--disable-slash-commands",
        "--tools", "Read,Grep,Glob", "--permission-mode", "dontAsk",
        "--settings", build_deny_settings(repo_root), "--json-schema", schema_str,
        "--output-format", "json", "--max-budget-usd", f"{max_budget_usd:.2f}",
    ]


def run_claude(
    req_path: Path, *, repo_root: Path = REPO_ROOT, handoff_root: Optional[Path] = None,
    extra_roots: Optional[List[Path]] = None, max_budget_usd: float = 0.50,
    timeout_sec: int = 600, max_daily_calls: int = DEFAULT_MAX_DAILY_CALLS, max_daily_usd: float = DEFAULT_MAX_DAILY_USD,
) -> Dict[str, Any]:
    env = ensure_subscription_env()
    raw_text = req_path.read_text(encoding="utf-8")
    req = json.loads(raw_text)
    validate_request(req, raw_text)
    h_root = handoff_root or (repo_root / "handoff")
    out_dir = h_root / req["id"]
    with tempfile.TemporaryDirectory(prefix="plepa_claude_stage_") as tmp_dir:
        stage_dir = Path(tmp_dir)
        staged = validate_and_stage_files(req, repo_root, stage_dir, extra_roots)
        usage = acquire_quota(h_root, req["id"], kind="ask", max_calls=max_daily_calls, max_usd=max_daily_usd, staged_files=staged)
        _atomic_write_json(out_dir / "request.json", req)
        cmd = build_command(repo_root, max_budget_usd)
        t0, stdout, envelope = time.time(), "", {}
        try:
            proc = subprocess.run(cmd, input=_build_prompt(req, staged).encode("utf-8"), cwd=str(stage_dir), env=env, capture_output=True, timeout=timeout_sec)
            stdout = proc.stdout.decode("utf-8", "replace")
            envelope = _load_envelope(stdout)
            if proc.returncode != 0 or envelope.get("is_error"):
                detail = envelope.get("result") or envelope.get("subtype") or proc.stderr.decode("utf-8", "replace")
                raise RuntimeError(f"claude.exe 실패(rc={proc.returncode}): {str(detail)[:400]}")
            envelope, resp = _parse_cli_response(stdout)
            usage["demoted_evidence_count"] = verify_evidence(resp, stage_dir)
            _atomic_write_json(out_dir / "response.json", resp)
            usage["state"] = "done"
        except Exception as exc:
            usage.update(state="failed", error=type(exc).__name__ if isinstance(exc, subprocess.TimeoutExpired) else f"{type(exc).__name__}: {str(exc)[:400]}")
            raise
        finally:
            usage.update({k: envelope.get(k) for k in ("total_cost_usd", "usage", "num_turns", "session_id")})
            usage["duration_sec"] = round(time.time() - t0, 2)
            _atomic_write_json(out_dir / "raw_cli_output.json", envelope or {"unparsed_stdout": stdout[:4000]})
            _atomic_write_json(out_dir / "usage.json", usage)
    return {"response": resp, "usage": usage, "out_dir": str(out_dir)}


def main() -> None:
    ap = argparse.ArgumentParser(description="Claude Code read-only bridge")
    ap.add_argument("request_json", type=Path)
    ap.add_argument("--allow-external-root", action="append", default=[])
    ap.add_argument("--max-budget-usd", type=float, default=0.50)
    ap.add_argument("--max-daily-calls", type=int, default=DEFAULT_MAX_DAILY_CALLS)
    ap.add_argument("--max-daily-usd", type=float, default=DEFAULT_MAX_DAILY_USD)
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()
    try:
        res = run_claude(
            args.request_json,
            extra_roots=[Path(x) for x in args.allow_external_root],
            max_budget_usd=args.max_budget_usd,
            timeout_sec=args.timeout,
            max_daily_calls=args.max_daily_calls,
            max_daily_usd=args.max_daily_usd,
        )
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        reason = f"{args.timeout}초 초과" if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
        raise SystemExit(f"[ask_claude] 중단: {reason}")
    print(json.dumps({"out_dir": res["out_dir"], "status": res["response"].get("status"), "usage": res["usage"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
