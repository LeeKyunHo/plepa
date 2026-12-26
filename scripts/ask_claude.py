"""경량 Claude Code 읽기 전용 브리지 래퍼 (물리 격리 스테이징 + 근거 실존 검증)."""
from __future__ import annotations

import argparse, copy, json, os, re, shutil, subprocess, tempfile, time, uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent
BRIDGE_DIR = REPO_ROOT / "scripts" / "claude_bridge"
RESPONSE_SCHEMA_PATH = BRIDGE_DIR / "response.schema.json"
DENY_SETTINGS_PATH = BRIDGE_DIR / "deny_settings.json"
ALLOWED_EXTS = {".py", ".json", ".md", ".txt", ".toml", ".yaml", ".yml"}
BLOCKED_SEGMENTS = {
    "data", "projects", "output", "temp", "assets", "handoff", ".git", ".env",
    ".plepa_state", "legacy", "genit", "novelchat", "pose_mapping.md",
}
SECRET_NAME_RE = re.compile(r"(?:^\.env|_token\.|(?:^|[_-])(?:secret|credential)s?(?:[_.-]|$))", re.IGNORECASE)
BILLING_ENV_KEYS = ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN")
REQUIRED_REQ_KEYS = {"id", "type", "question", "commit", "files", "facts", "hypotheses", "tried", "constraints", "content_note"}
REQ_TYPES = {"diagnose", "design", "review", "interpret"}
RESP_STATUSES = {"answered", "need_info", "out_of_scope"}
ID_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9_-])?$")
MAX_REQUEST_CHARS, MAX_FILES = 6000, 8
LINE_SUFFIX_RE = re.compile(r":(\d+)(?:-(\d+))?$")
VER_RE = re.compile(r"anthropic\.claude-code-([0-9.]+)")


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp_{uuid.uuid4().hex[:8]}_{path.name}"
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def ensure_subscription_env() -> Dict[str, str]:
    """API 과금 변수가 있으면 중단한다. 조용히 지우면 키가 새어 들어온 사실을 알 수 없다."""
    if found := [k for k in BILLING_ENV_KEYS if os.environ.get(k, "").strip()]:
        raise RuntimeError(f"API 과금 환경변수 감지로 중단: {', '.join(found)} (해제한 뒤 다시 실행하세요)")
    return {k: v for k, v in os.environ.items() if k.upper() not in BILLING_ENV_KEYS}


def build_deny_settings(repo_root: Path) -> str:
    """차단 설정의 {REPO}를 실제 저장소 경로(//c/... 형식)로 바꾼 JSON 문자열을 만든다."""
    posix = repo_root.resolve().as_posix()
    repo = f"//{posix[0].lower()}{posix[2:]}" if re.match(r"^[A-Za-z]:", posix) else f"/{posix}"
    settings = json.loads(DENY_SETTINGS_PATH.read_text(encoding="utf-8"))
    perms = settings["permissions"]
    perms["deny"] = [rule.replace("{REPO}", repo) for rule in perms["deny"]]
    return json.dumps(settings, ensure_ascii=False)


def find_claude_exe() -> str:
    env_bin = os.environ.get("CLAUDE_EXE", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    # npm의 claude.cmd는 JSON 인자의 따옴표를 깨뜨리므로 Windows에서는 exe만 찾는다.
    if which := shutil.which("claude.exe" if os.name == "nt" else "claude"):
        return which
    ver = lambda p: tuple(int(x) for x in m.group(1).split(".")) if (m := VER_RE.search(str(p))) else (0,)
    cands = sorted((Path.home() / ".vscode" / "extensions").glob("anthropic.claude-code-*/resources/native-binary/claude.exe"), key=ver, reverse=True)
    if cands:
        return str(cands[0])
    raise FileNotFoundError("claude.exe를 찾을 수 없습니다.")


def _strip_line_suffix(spec: str) -> Tuple[str, Optional[int], Optional[int]]:
    s = spec.strip().replace("\\", "/")
    m = LINE_SUFFIX_RE.search(s)
    return (s[: m.start()], int(m.group(1)), int(m.group(2) or m.group(1))) if m else (s, None, None)


def _has_blocked_part(rel: Path) -> bool:
    # Windows는 이름 끝의 점·공백을 무시하므로("data." == "data") 떼고 비교한다.
    parts = [part.rstrip(". ").lower() for part in rel.parts]
    return any(p in BLOCKED_SEGMENTS or p.endswith("_origin") or SECRET_NAME_RE.search(p) for p in parts)


def _check_safe_rel_path(rel_str: str) -> Path:
    if not rel_str or rel_str.startswith("/") or ":" in rel_str:
        raise ValueError(f"절대경로 또는 콜론 포함 경로 금지: {rel_str}")
    rel = Path(rel_str)
    if ".." in rel.parts or _has_blocked_part(rel):
        raise ValueError(f"허용되지 않은 경로: {rel_str}")
    if rel.suffix.lower() not in ALLOWED_EXTS:
        raise ValueError(f"허용되지 않은 확장자: {rel_str}")
    return rel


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
    roots, repo_res, staged = [r.resolve() for r in (extra_roots or [])], repo_root.resolve(), []
    if inside := [r for r in roots if r.is_relative_to(repo_res) or repo_res.is_relative_to(r)]:
        raise ValueError(f"외부 루트는 저장소와 겹칠 수 없습니다: {inside[0]}")
    for spec in req["files"]:
        rel_str, _, _ = _strip_line_suffix(spec)
        rel = _check_safe_rel_path(rel_str)
        if rel.parts[0] == "external":
            sub = Path(*rel.parts[1:])
            src = next((r / sub for r in roots if (r / sub).exists()), None)
            allowed = roots
        else:
            src, allowed = repo_res / rel, [repo_res]
        if src is None or src.is_symlink() or not src.is_file():
            raise ValueError(f"접근 불가: {rel_str}")
        # 정션·짧은 이름(8.3)으로 우회하지 못하도록 실제 경로로 한 번 더 검사한다.
        real = src.resolve()
        base = next((r for r in allowed if real.is_relative_to(r)), None)
        if base is None or _has_blocked_part(real.relative_to(base)):
            raise ValueError(f"허용 루트 이탈 또는 차단 경로: {rel_str}")
        dst = stage_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        staged.append(rel.as_posix())
    return staged


def check_daily_limits(handoff_root: Path, max_calls: int = 10, max_usd: float = 3.0) -> Tuple[int, float]:
    today, calls, usd = datetime.now().strftime("%Y-%m-%d"), 0, 0.0
    for p in (handoff_root.glob("*/usage.json") if handoff_root.exists() else ()):
        try:
            u = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if str(u.get("timestamp", "")).startswith(today):
            calls, usd = calls + 1, usd + float(u.get("total_cost_usd") or 0.0)
    if calls >= max_calls or usd >= max_usd:
        raise RuntimeError(f"일일 한도 초과: calls={calls}/{max_calls}, usd={usd:.4f}/{max_usd:.2f}")
    return calls, usd


def _split_evidence(evidence: str) -> List[str]:
    """'a.py:1-2, b.py:3' 또는 'a.py:1, 5-7'(경로 생략)을 개별 '경로:줄' 목록으로 나눈다."""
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
    """근거로 든 위치가 모두 실존하는 주장만 code_verified에 남긴다(주장의 옳고 그름은 판정하지 않음)."""
    kept, demoted = [], 0
    for item in resp.get("code_verified", []):
        ev = str(item.get("evidence", "")).strip()
        refs = _split_evidence(ev)
        bad = [r for r in refs if not _evidence_exists(r, stage_dir)]
        if refs and not bad:
            kept.append(item)
        else:
            demoted += 1
            resp.setdefault("inferred", []).append({"claim": item.get("claim", ""), "confidence": "low", "how_to_check": f"evidence 미존재/범위초과로 자동 강등: {', '.join(bad) or '(빈 근거)'} (원문: {ev})"})
    resp["code_verified"] = kept
    return demoted


def _parse_cli_response(stdout_text: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    env = json.loads(stdout_text)
    if isinstance(env.get("structured_output"), dict):
        resp = copy.deepcopy(env["structured_output"])  # 강등 처리가 원본 기록을 바꾸지 않게 복사
    else:
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(env.get("result", "")).strip(), flags=re.DOTALL).strip()
        resp = json.loads(raw)
    required = json.loads(RESPONSE_SCHEMA_PATH.read_text(encoding="utf-8"))["required"]
    if not isinstance(resp, dict) or resp.get("status") not in RESP_STATUSES or any(k not in resp for k in required):
        raise ValueError("응답이 스키마와 맞지 않습니다.")
    return env, resp


def _load_envelope(stdout_text: str) -> Dict[str, Any]:
    try:
        env = json.loads(stdout_text)
    except ValueError:
        return {}
    return env if isinstance(env, dict) else {}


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
    timeout_sec: int = 600, max_daily_calls: int = 10, max_daily_usd: float = 3.0,
) -> Dict[str, Any]:
    env = ensure_subscription_env()
    raw_text = req_path.read_text(encoding="utf-8")
    req = json.loads(raw_text)
    validate_request(req, raw_text)
    h_root = handoff_root or (repo_root / "handoff")
    check_daily_limits(h_root, max_daily_calls, max_daily_usd)
    out_dir = h_root / req["id"]
    if (out_dir / "usage.json").exists():
        raise ValueError(f"이미 사용한 id입니다: {req['id']} (이전 기록과 한도 집계 보호를 위해 새 id 사용)")
    with tempfile.TemporaryDirectory(prefix="plepa_claude_stage_") as tmp_dir:
        stage_dir = Path(tmp_dir)
        staged = validate_and_stage_files(req, repo_root, stage_dir, extra_roots)
        cmd = build_command(repo_root, max_budget_usd)
        usage: Dict[str, Any] = {"id": req["id"], "timestamp": datetime.now().isoformat(timespec="seconds"), "state": "started", "staged_files": staged}
        _atomic_write_json(out_dir / "request.json", req)
        _atomic_write_json(out_dir / "usage.json", usage)  # 실패·강제 종료한 호출도 일일 한도에 포함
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
    ap.add_argument("--timeout", type=int, default=600)
    args = ap.parse_args()
    try:
        res = run_claude(args.request_json, extra_roots=[Path(x) for x in args.allow_external_root], max_budget_usd=args.max_budget_usd, timeout_sec=args.timeout)
    except (ValueError, RuntimeError, OSError, subprocess.TimeoutExpired) as exc:
        # TimeoutExpired 문구에는 명령 전체가 들어가므로 짧게 바꾼다.
        reason = f"{args.timeout}초 초과" if isinstance(exc, subprocess.TimeoutExpired) else str(exc)
        raise SystemExit(f"[ask_claude] 중단: {reason}")
    print(json.dumps({"out_dir": res["out_dir"], "status": res["response"].get("status"), "usage": res["usage"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
