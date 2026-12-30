"""폴더를 새로 복사했을 때 끊긴 연결을 찾는 점검 CLI. 쓰는 순서는 docs/운영/새_폴더_복사_안내.md에 있습니다.

아무것도 고치지 않습니다. "고칠 것"이 하나라도 있으면 종료 코드 1을 돌려줍니다.
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Dict, List, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from plepa_engine import config, folder_env  # noqa: E402

Result = Tuple[str, str, List[str]]  # (정상/주의/고칠 것, 항목, 자세한 내용)
OK, WARN, BAD = "정상", "주의", "고칠 것"
NEEDED_MODULES = ("nicegui", "PIL", "cv2", "websocket", "imgutils")
SKIP_DOCS = ("docs/archive/", "docs/genit/", "docs/novelchat/", "scripts/archive/", "scripts/benchmarks/")
_LINK = re.compile(r"\]\(<?([^)>\s]+)>?\)")
_CODE = re.compile(r"```.*?```|`[^`\n]*`", re.S)
_FILE_NAME = re.compile(r"\.[A-Za-z0-9]{1,5}$")


def tracked_files(root: Path) -> List[str]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=root, capture_output=True, check=True).stdout
    return [name for name in out.decode("utf-8").split("\0") if name]


def _state(problems: List[str], level: str) -> str:
    return level if problems else OK


def sibling_folders(root: Path) -> List[Path]:
    """같은 저장소의 다른 작업 폴더와, 바로 옆에 있는 플에파 폴더."""
    done = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=root, capture_output=True, check=False)
    found = [Path(line[9:]) for line in done.stdout.decode("utf-8", "replace").splitlines() if line.startswith("worktree ")]
    found += [p for p in root.parent.iterdir() if (p / "plepa_engine").is_dir()]
    unique = {p.resolve() for p in found if ".claude" not in p.parts and p.is_dir()}
    return sorted(unique - {root.resolve()})


def _port_of(folder: Path) -> int:
    """다른 폴더의 화면 포트. folder.env가 없는 예전 폴더는 app.py에 적힌 값을 봅니다."""
    if (folder / folder_env.FILE_NAME).is_file():
        return folder_env.folder_port(folder)
    app = folder / "plepa_gui" / "app.py"
    match = re.search(r"port: int = (\d+)", app.read_text(encoding="utf-8")) if app.is_file() else None
    return int(match.group(1)) if match else 0


def check_identity(root: Path) -> Result:
    if not (root / folder_env.FILE_NAME).is_file():
        return BAD, "폴더 이름과 포트", [f"{folder_env.FILE_NAME}이 없습니다."]
    port, name = folder_env.folder_port(root), folder_env.read_folder_env(root)["PLEPA_FOLDER"]
    problems = []
    for other in sibling_folders(root):
        if _port_of(other) == port:
            problems.append(f"포트 {port}를 {other.name} 폴더도 씁니다.")
        if folder_env.read_folder_env(other)["PLEPA_FOLDER"] == name:
            problems.append(f"이름 '{name}'을 {other.name} 폴더도 씁니다.")
    return _state(problems, BAD), "폴더 이름과 포트", problems or [f"{name}, 포트 {port}"]


def check_python(root: Path) -> Result:
    declared = folder_env.read_folder_env(root)["PLEPA_PYTHON"]
    own = root / ".venv" / "Scripts" / "python.exe"
    if not own.is_file() and not (declared and (root / declared.replace("\\", "/")).is_file()):
        return BAD, "파이썬", [".venv도 없고 folder.env의 PLEPA_PYTHON도 가리키는 파일이 없습니다."]
    code = f"import importlib.util as u; print(' '.join(m for m in {NEEDED_MODULES!r} if not u.find_spec(m)))"
    python = folder_env.folder_python(root)
    done = subprocess.run([str(python), "-c", code], capture_output=True, text=True, check=False)
    missing = done.stdout.split() if done.returncode == 0 else [done.stderr.strip()[-200:]]
    return _state(missing, BAD), "파이썬", [f"설치 안 됨: {m}" for m in missing] or [str(python)]


def broken_links(root: Path, files: List[str]) -> List[str]:
    """문서 링크 가운데 이 폴더에 없는 파일을 가리키거나 PC의 절대 경로를 적은 것."""
    problems = []
    for name in files:
        if not name.endswith(".md") or name.startswith(SKIP_DOCS) or not (root / name).is_file():
            continue
        text = _CODE.sub("", (root / name).read_text(encoding="utf-8", errors="replace"))
        for raw in _LINK.findall(text):
            target = urllib.parse.unquote(raw).split("#")[0]
            if target.startswith("file:"):
                problems.append(f"{name}: 절대 경로 {target}")
            elif re.match(r"[a-z]+:", target) or not ("/" in target or _FILE_NAME.search(target)):
                continue
            elif not ((root / name).parent / target).exists():
                problems.append(f"{name}: {target}")
    return problems


def check_links(root: Path, files: List[str]) -> Result:
    problems = broken_links(root, files)
    return _state(problems, BAD), "문서 링크", problems


def check_other_ports(root: Path, files: List[str]) -> Result:
    """안내 문서와 실행 파일에 다른 폴더의 화면 포트가 남았는지 봅니다."""
    others = {_port_of(p) for p in sibling_folders(root)} - {0, folder_env.folder_port(root)}
    problems = []
    for name in files:
        if name.startswith(SKIP_DOCS + ("tests/",)) or Path(name).name in {"개발일지.md", "ANIMA_BRANCH.md", "새_폴더_복사_안내.md"}:
            continue
        if not name.endswith((".md", ".txt", ".bat", ".ps1", ".py")) or not (root / name).is_file():
            continue
        for no, line in enumerate((root / name).read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if "PLEPA_PORT" in line:
                continue
            problems += [f"{name}:{no} ({port})" for port in others if re.search(rf"(?<!\d){port}(?!\d)", line)]
    return _state(problems, WARN), "다른 폴더의 포트가 적힌 곳", problems


def _available_models(host: str) -> Dict[str, List[str]]:
    """ComfyUI가 읽을 수 있는 파일 이름. 조회만 하고 작업은 넣지 않습니다."""
    nodes = {"CheckpointLoaderSimple": "ckpt_name", "CLIPLoader": "clip_name", "VAELoader": "vae_name"}
    found = {}
    for node, field in nodes.items():
        with urllib.request.urlopen(f"http://{host}/object_info/{node}", timeout=10) as resp:
            found[node] = json.load(resp)[node]["input"]["required"][field][0]
    return found


def check_comfy(host: str) -> Result:
    needed = {
        "CheckpointLoaderSimple": config.DEFAULT_ANIMA_CKPT, "CLIPLoader": config.ANIMA_CLIP, "VAELoader": config.ANIMA_VAE,
    }
    try:
        found = _available_models(host)
    except (OSError, KeyError, ValueError, IndexError, TypeError) as ex:
        return WARN, "ComfyUI와 모델", [f"{host}에서 목록을 읽지 못했습니다. 켠 뒤 다시 점검하세요. ({type(ex).__name__})"]
    problems = [f"{name} 없음" for node, name in needed.items() if name not in found[node]]
    return _state(problems, BAD), "ComfyUI와 모델", problems or list(needed.values())


def check_left_behind(root: Path) -> Result:
    """Git에 없어서 복사 때 따라오지 않는 파일. 없어도 그림은 나오고 해당 기능만 막힙니다."""
    optional = {
        "cloudflared.exe": "외부 접속(start_remote)",
        "models/censor_seg.pt": "SDXL 검열 처리",
        "sam2.1_s.pt": "SDXL 검열 처리",
    }
    problems = [f"{name}: {use}에 필요" for name, use in optional.items() if not (root / name).is_file()]
    return _state(problems, WARN), "Git에 없는 파일", problems


def run_checks(root: Path = ROOT, comfy_host: str = config.COMFY_HOST) -> List[Result]:
    files = tracked_files(root)
    return [
        check_identity(root), check_python(root), check_comfy(comfy_host),
        check_links(root, files), check_other_ports(root, files), check_left_behind(root),
    ]


def main() -> int:
    config.configure_stdio()
    parser = argparse.ArgumentParser(description="복사한 폴더의 끊긴 연결을 찾습니다. 고치지는 않습니다.")
    parser.add_argument("--comfy", default=config.COMFY_HOST, help="ComfyUI 주소")
    parser.add_argument("--all", action="store_true", help="항목마다 전부 출력 (기본은 10개까지)")
    args = parser.parse_args()
    results = run_checks(comfy_host=args.comfy)
    for state, title, details in results:
        print(f"[{state}] {title}" + (f" {len(details)}건" if state != OK else ""))
        shown = details if args.all else details[:10]
        for line in shown:
            print(f"    {line}")
        if len(shown) < len(details):
            print(f"    ... {len(details) - len(shown)}건 더 (--all로 전부 보기)")
    return int(any(state == BAD for state, _, _ in results))


if __name__ == "__main__":
    raise SystemExit(main())
