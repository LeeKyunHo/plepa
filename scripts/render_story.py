"""이야기 파일(JSON)대로 장면 그림을 순서대로 뽑습니다. 형식은 docs/애니마/스토리_이미지_가이드.md를 보세요."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plepa_engine.anima_story import cut_notes, load_cast, load_story, plan_cuts, pose_db, scene_words  # noqa: E402
from plepa_engine.anima_story_render import render_story  # noqa: E402
from plepa_engine.services.character_service import default_character_service  # noqa: E402

DEFAULT_OUT = Path(__file__).resolve().parents[1] / "output" / "stories"


def main() -> int:
    parser = argparse.ArgumentParser(prog="render_story", description="이야기 순서대로 애니마 그림 뽑기")
    parser.add_argument("story", type=Path, help="이야기 파일(JSON)")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="저장 폴더 (기본: output/stories)")
    parser.add_argument("--plan", action="store_true", help="그리지 않고 장면별 포즈 배치만 보여 줌")
    parser.add_argument("--words", action="store_true", help="이 이야기의 세계관에서 쓸 수 있는 상황 낱말 목록")
    parser.add_argument("--mock", action="store_true", help="ComfyUI 없이 빈 그림으로 흐름만 확인")
    args = parser.parse_args()
    try:
        story = load_story(args.story)
        if args.words:
            for word, codes in sorted(scene_words(pose_db(), story["world"]).items()):
                print(f"{word}: {', '.join(codes)}")
            return 0
        db = pose_db()
        cast = load_cast(story, default_character_service)
        cuts = plan_cuts(story, cast, db)
        if args.plan:
            for cut in cuts:
                print(f"{cut.number:3d}. {'+'.join(cut.who):12s} {cut.pose:5s} {db[cut.pose].label} | {cut.text}")
                for note in cut_notes(cut, cast, db):
                    print(f"       [주의] {note}")
            return 0
        report = render_story(args.story, args.out, mock=args.mock,
                              on_cut=lambda cut, state: print(f"[{cut.number}/{len(cuts)}] {cut.name} {state}", flush=True))
    except (ValueError, ConnectionError, FileNotFoundError) as error:
        print(f"[오류] {error}")
        return 1
    print(f"이야기 페이지: {report['page']}\n인물별 검수: {report['sheet']}")
    if report["failed"]:
        print(f"[실패] 장면 {report['failed']}. 같은 명령을 다시 실행하면 이 장면만 뽑습니다.")
    return 1 if report["failed"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
