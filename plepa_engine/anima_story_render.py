"""
plepa_engine.anima_story_render
이야기 계획(anima_story)대로 그림을 뽑고, 읽는 순서 페이지와 인물별 검수 시트를 만듭니다.
"""

from __future__ import annotations

import hashlib
import html
import json
import shutil
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from PIL import Image, ImageDraw

from plepa_engine.anima_story import Cut, load_cast, load_story, plan_cuts
from plepa_engine.models import CharacterConfig
from plepa_engine.services.character_service import default_character_service
from plepa_engine.services.generation_service import GenerationParams, GenerationService

MANIFEST = "story.json"
PAGE = "index.html"
SHEET = "인물별_검수.png"
STORY_ROSTER = "default"
_THUMB = (208, 304)
_CSS = (
    "body{margin:0 auto;max-width:720px;padding:16px;background:#15161a;color:#ececf1;font:17px/1.7 sans-serif}"
    "h1{font-size:24px}h2{font-size:19px;margin:40px 0 8px;color:#e8b86d}figure{margin:0 0 28px}"
    "img{width:100%;border-radius:10px;display:block}figcaption{padding:10px 2px}small{color:#8c8f9c}"
)


class _StoryCharacters:
    """배치 엔진에 이야기 옷을 입은 캐릭터를 건네는 창구."""

    def __init__(self, cast: Dict[str, CharacterConfig]):
        self._cast = cast

    def resolve_characters(self, expr: str, roster: str = STORY_ROSTER) -> List[Tuple[CharacterConfig, str]]:
        return [(self._cast[expr], roster)]


def lora_text(cut: Cut, cast: Dict[str, CharacterConfig]) -> Optional[str]:
    """함께 나오는 사람의 LoRA까지 모두 겁니다. 아무도 없으면 None입니다."""
    found: Dict[str, float] = {}
    for who in cut.who:
        lora = getattr(cast.get(who), "lora", None)
        if lora is not None and lora.name:
            found.setdefault(lora.name, float(lora.weight))
    return ",".join(f"{name}:{weight}" for name, weight in found.items()) or None


def cut_params(cut: Cut, cast: Dict[str, CharacterConfig], folder: Path, **options: Any) -> GenerationParams:
    return GenerationParams(
        character_expr=cut.who[0], co_char=",".join(cut.who[1:]) or None, pose_expr=cut.pose, roster=STORY_ROSTER,
        engine="anima", bg=cut.background or None, custom_pos=cut.extra or None, lora=lora_text(cut, cast),
        seed=cut.seed, out_dir=str(folder / "_cuts" / f"{cut.number:03d}"), overwrite=True, **options,
    )


def _signature(cut: Cut, cast: Dict[str, CharacterConfig]) -> str:
    """그림이 달라지는 값만 모은 표시. 글(text)이나 순서만 바뀐 장면은 다시 그리지 않습니다."""
    looks = [(w, cast[w].sdxl_positive, lora_text(cut, cast)) for w in cut.who if w in cast]
    raw = json.dumps([cut.who, cut.pose, cut.background, cut.seed, cut.extra, looks], ensure_ascii=False)
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]


def _names(cut: Cut, cast: Dict[str, CharacterConfig]) -> List[str]:
    return [cast[w].name.split(" (")[0] if w in cast else "상대역" for w in cut.who]


def _read_manifest(folder: Path) -> Dict[str, Any]:
    path = folder / MANIFEST
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def write_page(folder: Path, title: str, rows: List[Dict[str, Any]]) -> Path:
    parts = [f"<!doctype html><html lang='ko'><meta charset='utf-8'><meta name='viewport' content='width=device-width'>"
             f"<title>{html.escape(title)}</title><style>{_CSS}</style><h1>{html.escape(title)}</h1>"]
    act = None
    for row in rows:
        if row["act"] != act:
            act = row["act"]
            parts.append(f"<h2>{html.escape(act)}</h2>")
        parts.append(f"<figure><img loading='lazy' src='{html.escape(row['file'])}' alt=''><figcaption>{html.escape(row['text'])}"
                     f"<br><small>{row['number']}. {html.escape(' · '.join(row['names']))} · {row['pose']}</small></figcaption></figure>")
    path = folder / PAGE
    path.write_text("\n".join(parts), encoding="utf-8")
    return path


def write_sheet(folder: Path, rows: List[Dict[str, Any]]) -> Path:
    """한 줄에 한 사람씩 모읍니다. 머리색·눈색·옷·톤이 혼자 튀는 장을 한눈에 찾는 용도입니다."""
    lines: Dict[str, List[Dict[str, Any]]] = {}
    for row in rows:
        for who in row["who"]:
            lines.setdefault(who, []).append(row)
    w, h = _THUMB
    sheet = Image.new("RGB", (max((len(v) for v in lines.values()), default=1) * w, max(len(lines), 1) * h), "white")
    draw = ImageDraw.Draw(sheet)
    for y, (who, items) in enumerate(lines.items()):
        for x, row in enumerate(items):
            with Image.open(folder / row["file"]) as image:
                thumb = image.convert("RGB")
            thumb.thumbnail((w - 4, h - 4))
            sheet.paste(thumb, (x * w, y * h))
            draw.text((x * w + 5, y * h + 4), f"{who} {row['number']}", fill="red", font_size=22, stroke_width=2, stroke_fill="white")
    path = folder / SHEET
    sheet.save(path)
    return path


def render_story(story_path: Path, out_root: Path, *, on_cut: Callable[[Cut, str], None] = lambda cut, state: None,
                 char_svc: Any = default_character_service, **options: Any) -> Dict[str, Any]:
    """이야기 전체를 그립니다. 이미 그린 장면은 내용이 같으면 건너뜁니다. 실패한 장면은 failed에 모읍니다."""
    story = load_story(story_path)
    cast = load_cast(story, char_svc)
    cuts = plan_cuts(story, cast)
    folder = Path(out_root) / Path(story_path).stem
    folder.mkdir(parents=True, exist_ok=True)
    done = {row["signature"]: row for row in _read_manifest(folder).get("cuts", []) if (folder / row["file"]).is_file()}
    service = GenerationService(character_svc=_StoryCharacters(cast))
    rows: List[Dict[str, Any]] = []
    failed: List[int] = []
    for cut in cuts:
        signature = _signature(cut, cast)
        row = {"number": cut.number, "who": list(cut.who), "names": _names(cut, cast), "pose": cut.pose, "text": cut.text, "act": cut.act, "seed": cut.seed, "signature": signature}
        old = done.get(signature)
        if old:
            row.update(file=old["file"], warnings=old.get("warnings", []))
            on_cut(cut, "그대로 사용")
        else:
            results = service.run_batch(cut_params(cut, cast, folder, **options), quiet=True)
            if not results or not results[0].success or not results[0].image_path:
                failed.append(cut.number)
                on_cut(cut, f"실패: {results[0].error_message if results else '만들 포즈가 없습니다'}")
                continue
            result = results[0]
            file = f"{cut.name}_{signature[:6]}{Path(result.image_path).suffix}"
            shutil.copyfile(result.image_path, folder / file)
            warnings = [w for w in [result.qc_reason if result.qc_passed is not True else None, *(result.qc_warnings or [])] if w]
            row.update(file=file, warnings=warnings)
            on_cut(cut, "완료" + (f" · 확인 필요: {'; '.join(warnings)}" if warnings else ""))
        rows.append(row)
        record = {"title": story["title"], "cuts": rows + [r for s, r in done.items() if s not in {x["signature"] for x in rows}]}
        (folder / MANIFEST).write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / MANIFEST).write_text(json.dumps({"title": story["title"], "cuts": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"folder": folder, "page": write_page(folder, story["title"], rows), "sheet": write_sheet(folder, rows), "cuts": rows, "failed": failed}
