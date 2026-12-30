"""
plepa_engine.anima_compare
같은 시드로 "한 가지만 바꾼 그림"을 나란히 뽑아 문제의 원인을 가립니다. 쓰는 순서는 docs/애니마/문제_해결_방법.md에 있습니다.
"""

from __future__ import annotations

import json
import time
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Sequence, Tuple

from PIL import Image, ImageDraw

from plepa_engine import anima
from plepa_engine.anima_story import load_cast, load_story, plan_cuts
from plepa_engine.anima_story_render import _StoryCharacters, cut_params
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.generation_service import GenerationParams, GenerationService

BASELINE = "기준"
SHEET = "비교.png"
RECORD = "기록.md"
_CHANGES = {"replace", "add", "add_negative", "params"}
_CELL = (330, 480)


def load_trial(path: Path) -> Dict[str, Any]:
    trial = json.loads(Path(path).read_text(encoding="utf-8"))
    missing = [key for key in ("question", "suspect", "jobs", "seeds", "variants") if not trial.get(key)]
    if missing:
        raise ValueError(f"시험 파일에 빠진 항목: {', '.join(missing)}")
    if BASELINE in trial["variants"]:
        raise ValueError(f"'{BASELINE}'은 자동으로 들어갑니다. 다른 이름을 쓰세요")
    for name, change in trial["variants"].items():
        unknown = set(change) - _CHANGES
        if unknown or not change:
            raise ValueError(f"{name}: 쓸 수 있는 항목은 {', '.join(sorted(_CHANGES))}입니다")
    return trial


def _job_params(job: Dict[str, Any], roster: str) -> Tuple[GenerationParams, Any]:
    """시험할 그림 하나. 이야기 장면({"story", "cut"})이나 캐릭터와 포즈({"char", "pose", "co_char"})로 적습니다."""
    if "story" in job:
        story = load_story(Path(job["story"]))
        cast = load_cast(story, default_character_service)
        cut = next((c for c in plan_cuts(story, cast) if c.number == job["cut"]), None)
        if cut is None:
            raise ValueError(f"{job['story']}에 {job['cut']}번 장면이 없습니다")
        return cut_params(cut, cast, Path("unused")), _StoryCharacters(cast)
    return GenerationParams(character_expr=job["char"], pose_expr=job["pose"], co_char=job.get("co_char"),
                            roster=job.get("roster", roster), engine="anima", overwrite=True), None


def job_name(job: Dict[str, Any]) -> str:
    return f"장면{job['cut']}" if "story" in job else "+".join(filter(None, (job["char"], job.get("co_char")))) + f"_{job['pose']}"


@contextmanager
def _changed(change: Dict[str, Any], used: set) -> Iterator[None]:
    """생성 직전의 최종 문구를 바꿉니다. 실제로 바뀐 낱말을 used에 남겨, 헛시험을 걸러 냅니다."""
    original: Callable[..., Dict[str, Any]] = anima.build_item_workflow

    def swap(text: str) -> str:
        for old, new in change.get("replace", {}).items():
            if old in text:
                used.add(old)
                text = text.replace(old, new)
        return text

    def build(plan: Any, params: Any, loras: Any, positive: str, negative: str, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        guides = kwargs.get("guides")
        if guides is not None:
            kwargs["guides"] = replace(guides, regions=tuple((swap(text), mask) for text, mask in guides.regions))
        positive = ", ".join(filter(None, (swap(positive), change.get("add"))))
        negative = ", ".join(filter(None, (negative, change.get("add_negative"))))
        return original(plan, params, loras, positive, negative, *args, **kwargs)

    anima.build_item_workflow = build
    try:
        yield
    finally:
        anima.build_item_workflow = original


def run_trial(trial: Dict[str, Any], out: Path, mock: bool = False, log: Callable[[str], None] = print) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for job in trial["jobs"]:
        base, characters = _job_params(job, trial.get("roster", "default"))
        service = GenerationService(character_svc=characters) if characters else GenerationService()
        for name, change in {BASELINE: {}, **trial["variants"]}.items():
            used: set = set()
            for seed in trial["seeds"]:
                params = replace(base, **{"auto_qc": False, **change.get("params", {}), "seed": seed, "mock": mock,
                                          "out_dir": str(out / "_원본" / job_name(job) / name / str(seed))})
                start = time.monotonic()
                with _changed(change, used):
                    results = service.run_batch(params, quiet=True)
                if not results or not results[0].success:
                    raise RuntimeError(f"{job_name(job)} / {name} / 시드 {seed}: 그림을 만들지 못했습니다")
                rows.append({"job": job_name(job), "variant": name, "seed": seed, "path": str(results[0].image_path),
                             "seconds": round(time.monotonic() - start, 1)})
                log(f"  {job_name(job)} | {name} | 시드 {seed} | {rows[-1]['seconds']}초")
            unused = set(change.get("replace", {})) - used
            if unused:
                log(f"  [주의] {job_name(job)} / {name}: 문구에 없어 바뀌지 않음 → {', '.join(sorted(unused))}")
                rows[-1]["unused"] = sorted(unused)
    return rows


def write_sheet(rows: Sequence[Dict[str, Any]], out: Path) -> Path:
    """한 줄이 한 가지 방법, 한 칸이 시드 하나입니다. 세로로 비교합니다."""
    lines: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
    for row in rows:
        lines.setdefault((row["job"], row["variant"]), []).append(row)
    w, h = _CELL
    sheet = Image.new("RGB", (max(map(len, lines.values())) * w, len(lines) * h), "white")
    for y, ((job, variant), items) in enumerate(lines.items()):
        for x, row in enumerate(items):
            with Image.open(row["path"]) as image:
                thumb = image.convert("RGB")
            thumb.thumbnail((w - 4, h - 4))
            sheet.paste(thumb, (x * w, y * h))
        number = list(dict.fromkeys(r["variant"] for r in rows)).index(variant)
        ImageDraw.Draw(sheet).text((5, y * h + 4), f"{job.encode('ascii', 'ignore').decode()} #{number}", fill="red",
                                   font_size=22, stroke_width=2, stroke_fill="white")
    path = out / SHEET
    sheet.save(path)
    return path


def write_record(trial: Dict[str, Any], rows: Sequence[Dict[str, Any]], out: Path) -> Path:
    """가이드에 그대로 옮길 기록 틀. 눈으로 본 판정만 채우면 됩니다."""
    names = list(dict.fromkeys(r["variant"] for r in rows))
    lines = [f"### {trial['question']}", "", "- **증상:** ", f"- **의심한 원인:** {trial['suspect']}",
             f"- **확인한 방법:** 그림 {len(trial['jobs'])}종, 시드 {len(trial['seeds'])}개, 한 번에 한 가지만 바꿈", "",
             "| 번호 | 바꾼 것 | 장당 시간 | 좋아진 장 / 전체 | 새로 생긴 문제 |", "|---|---|---|---|---|"]
    for number, name in enumerate(names):
        mine = [r for r in rows if r["variant"] == name]
        seconds = sorted(r["seconds"] for r in mine)[len(mine) // 2]
        skipped = sorted({w for r in mine for w in r.get("unused", [])})
        note = f" (적용 안 된 문구: {', '.join(skipped)})" if skipped else ""
        lines.append(f"| {number} | {name}{note} | {seconds}초 |  / {len(mine)} |  |")
    lines += ["", "- **결정:** 채택 / 버림 / 미해결. 이유: ", "- **다음에 같은 문제가 생기면:** 1.  2.  3. ", ""]
    path = out / RECORD
    path.write_text("\n".join(lines), encoding="utf-8")
    return path
