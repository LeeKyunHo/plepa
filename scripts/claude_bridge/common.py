"""Claude 브리지(ask/delegate) 공용 가드·격리 스테이징·한도 락·CLI 탐색 모듈."""
from __future__ import annotations

import copy
import json
import os
import re
import shutil
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
BRIDGE_DIR = REPO_ROOT / "scripts" / "claude_bridge"
ALLOWED_EXTS = {".py", ".json", ".md", ".txt", ".toml", ".yaml", ".yml"}
BLOCKED_SEGMENTS = {
    "data", "projects", "output", "temp", "assets", "handoff", ".git", ".env",
    ".plepa_state", "legacy", "genit", "novelchat", "pose_mapping.md",
}
SECRET_NAME_RE = re.compile(r"(?:^\.env|_token\.|(?:^|[_-])(?:secret|credential)s?(?:[_.-]|$))", re.IGNORECASE)
BILLING_ENV_KEYS = (
    "ANTHROPIC_API_KEY",
    "ANTHROPIC_AUTH_TOKEN",
    "ANTHROPIC_BASE_URL",
    "CLAUDE_CODE_USE_BEDROCK",
    "CLAUDE_CODE_USE_VERTEX",
)
ID_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9._-]{0,62}[A-Za-z0-9_-])?$")
DEFAULT_MAX_DAILY_CALLS = 20
DEFAULT_MAX_DAILY_USD = 6.0
LINE_SUFFIX_RE = re.compile(r":(\d+)(?:-(\d+))?$")
VER_RE = re.compile(r"anthropic\.claude-code-([0-9.]+)")


def atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp_{uuid.uuid4().hex[:8]}_{path.name}"
    try:
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def atomic_write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.parent / f".tmp_{uuid.uuid4().hex[:8]}_{path.name}"
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)


def ensure_subscription_env() -> Dict[str, str]:
    """API 과금·엔드포인트 전환 변수가 있으면 조용히 지우지 않고 즉시 중단합니다."""
    if found := [k for k in BILLING_ENV_KEYS if os.environ.get(k, "").strip()]:
        raise RuntimeError(f"API 과금/우회 환경변수 감지로 중단: {', '.join(found)} (해제 후 다시 실행하세요)")
    return {k: v for k, v in os.environ.items() if k.upper() not in BILLING_ENV_KEYS}


def repo_to_rule_prefix(repo_root: Path) -> str:
    posix = repo_root.resolve().as_posix()
    return f"//{posix[0].lower()}{posix[2:]}" if re.match(r"^[A-Za-z]:", posix) else f"/{posix}"


def build_deny_settings_from_file(settings_path: Path, repo_root: Path) -> str:
    repo = repo_to_rule_prefix(repo_root)
    home = repo_to_rule_prefix(Path.home())
    settings = json.loads(settings_path.read_text(encoding="utf-8"))
    perms = settings["permissions"]
    perms["deny"] = [rule.replace("{REPO}", repo).replace("{HOME}", home) for rule in perms["deny"]]
    return json.dumps(settings, ensure_ascii=False)


def find_claude_exe() -> str:
    env_bin = os.environ.get("CLAUDE_EXE", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    if which := shutil.which("claude.exe" if os.name == "nt" else "claude"):
        return which
    ver = lambda p: tuple(int(x) for x in m.group(1).split(".")) if (m := VER_RE.search(str(p))) else (0,)
    cands = sorted(
        (Path.home() / ".vscode" / "extensions").glob("anthropic.claude-code-*/resources/native-binary/claude.exe"),
        key=ver,
        reverse=True,
    )
    if cands:
        return str(cands[0])
    raise FileNotFoundError("claude.exe를 찾을 수 없습니다.")


def strip_line_suffix(spec: str) -> Tuple[str, Optional[int], Optional[int]]:
    s = spec.strip().replace("\\", "/")
    m = LINE_SUFFIX_RE.search(s)
    return (s[: m.start()], int(m.group(1)), int(m.group(2) or m.group(1))) if m else (s, None, None)


def has_blocked_part(rel: Path) -> bool:
    parts = [part.rstrip(". ").lower() for part in rel.parts]
    return any(p in BLOCKED_SEGMENTS or p.endswith("_origin") or SECRET_NAME_RE.search(p) for p in parts)


def check_safe_rel_path(rel_str: str) -> Path:
    if not rel_str or rel_str.startswith("/") or ":" in rel_str:
        raise ValueError(f"절대경로 또는 콜론 포함 경로 금지: {rel_str}")
    rel = Path(rel_str)
    if ".." in rel.parts or has_blocked_part(rel):
        raise ValueError(f"허용되지 않은 경로: {rel_str}")
    if rel.suffix.lower() not in ALLOWED_EXTS:
        raise ValueError(f"허용되지 않은 확장자: {rel_str}")
    return rel


def validate_and_stage_files(
    files: List[str],
    repo_root: Path,
    stage_dir: Path,
    extra_roots: Optional[List[Path]] = None,
) -> List[str]:
    roots, repo_res, staged = [r.resolve() for r in (extra_roots or [])], repo_root.resolve(), []
    stage_res = stage_dir.resolve()
    if stage_res == repo_res or stage_res.is_relative_to(repo_res) or repo_res.is_relative_to(stage_res):
        raise ValueError(f"스테이징 폴더는 저장소와 겹칠 수 없습니다: {stage_res}")
    if inside := [r for r in roots if r.is_relative_to(repo_res) or repo_res.is_relative_to(r)]:
        raise ValueError(f"외부 루트는 저장소와 겹칠 수 없습니다: {inside[0]}")
    for spec in files:
        rel_str, _, _ = strip_line_suffix(spec)
        rel = check_safe_rel_path(rel_str)
        if rel.parts[0] == "external":
            sub = Path(*rel.parts[1:])
            src = next((r / sub for r in roots if (r / sub).exists()), None)
            allowed = roots
        else:
            src, allowed = repo_res / rel, [repo_res]
        if src is None or src.is_symlink() or not src.is_file():
            raise ValueError(f"접근 불가: {rel_str}")
        real = src.resolve()
        base = next((r for r in allowed if real.is_relative_to(r)), None)
        if base is None or has_blocked_part(real.relative_to(base)):
            raise ValueError(f"허용 루트 이탈 또는 차단 경로: {rel_str}")
        dst = stage_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        staged.append(rel.as_posix())
    return staged


def check_daily_limits(
    handoff_root: Path,
    max_calls: int = DEFAULT_MAX_DAILY_CALLS,
    max_usd: float = DEFAULT_MAX_DAILY_USD,
) -> Tuple[int, float]:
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


@contextmanager
def _bridge_lock(handoff_root: Path, timeout_sec: float = 10.0) -> Iterator[None]:
    handoff_root.mkdir(parents=True, exist_ok=True)
    lock_path = handoff_root / ".bridge.lock"
    deadline = time.time() + timeout_sec
    fd = None
    while fd is None:
        try:
            fd = os.open(str(lock_path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, str(os.getpid()).encode("ascii"))
        except FileExistsError:
            if time.time() >= deadline:
                raise RuntimeError(f"브리지 락 대기 시간 초과: {lock_path}")
            time.sleep(0.05)
    try:
        yield
    finally:
        try:
            os.close(fd)
        finally:
            lock_path.unlink(missing_ok=True)


def acquire_quota(
    handoff_root: Path,
    req_id: str,
    *,
    kind: str,
    max_calls: int = DEFAULT_MAX_DAILY_CALLS,
    max_usd: float = DEFAULT_MAX_DAILY_USD,
    staged_files: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """락 안에서 한도 검사 + id 중복 검사 + started 기록을 원자적으로 수행합니다."""
    with _bridge_lock(handoff_root):
        check_daily_limits(handoff_root, max_calls, max_usd)
        out_dir = handoff_root / req_id
        if (out_dir / "usage.json").exists():
            raise ValueError(f"이미 사용한 id입니다: {req_id} (이전 기록과 한도 집계 보호를 위해 새 id 사용)")
        usage: Dict[str, Any] = {
            "id": req_id,
            "kind": kind,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "state": "started",
            "staged_files": list(staged_files or []),
        }
        atomic_write_json(out_dir / "usage.json", usage)
        return usage


def load_envelope(stdout_text: str) -> Dict[str, Any]:
    try:
        env = json.loads(stdout_text)
    except ValueError:
        return {}
    return env if isinstance(env, dict) else {}


def parse_structured_response(stdout_text: str, schema_path: Path, allowed_statuses: set[str]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    env = json.loads(stdout_text)
    if isinstance(env.get("structured_output"), dict):
        resp = copy.deepcopy(env["structured_output"])
    else:
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", str(env.get("result", "")).strip(), flags=re.DOTALL).strip()
        resp = json.loads(raw)
    required = json.loads(schema_path.read_text(encoding="utf-8"))["required"]
    if not isinstance(resp, dict) or resp.get("status") not in allowed_statuses or any(k not in resp for k in required):
        raise ValueError("응답이 스키마와 맞지 않습니다.")
    return env, resp
