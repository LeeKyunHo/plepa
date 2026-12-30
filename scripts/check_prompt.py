"""그림을 뽑기 전에 캐릭터와 포즈 문구를 점검하고, 최종 문구를 보여 줍니다. 파일은 바꾸지 않습니다.

예: python scripts/check_prompt.py -r anima_lora_test -c kar -p U21
    python scripts/check_prompt.py --poses
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from plepa_engine.anima_grades import load_grades, pose_stamps  # noqa: E402
from plepa_engine.anima_preview import current_checkpoint, preview  # noqa: E402
from plepa_engine.anima_prompt_rules import character_text, check_character_text, check_pose  # noqa: E402
from plepa_engine.services.character_service import default_character_service  # noqa: E402
from plepa_engine.services.pose_service import default_pose_service  # noqa: E402


def _show(title: str, notes: list) -> int:
    print(f"[{'확인' if notes else '정상'}] {title}")
    for note in notes:
        print(f"  - {note}")
    return len(notes)


def _check_poses(db: dict) -> int:
    grades = load_grades()
    count = 0
    for code in pose_stamps():
        notes = check_pose(db[code])
        if code not in grades:
            notes.append("시험 기록이 없습니다")
        elif grades[code]["stale"]:
            notes.append("시험한 뒤 포즈가 바뀌었습니다. 다시 뽑고 build_pose_grades.py --add로 적습니다")
        if notes:
            count += _show(f"{code} {db[code].label}", notes)
    print(f"포즈 {len(pose_stamps())}개 점검, 확인할 점 {count}개")
    return count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("-r", "--roster", default="default", help="작품")
    parser.add_argument("-c", "--char", help="캐릭터 식별자")
    parser.add_argument("-p", "--pose", help="최종 문구를 볼 포즈 코드")
    parser.add_argument("--co-char", default="", help="함께 나올 캐릭터 식별자(쉼표로 구분)")
    parser.add_argument("--poses", action="store_true", help="애니마 포즈 전체를 점검")
    args = parser.parse_args()
    if not args.char and not args.poses:
        parser.error("-c 또는 --poses가 필요합니다")
    db = default_pose_service.load_pose_db(engine="anima", roster=None if args.poses else args.roster)
    count = _check_poses(db) if args.poses else 0
    if args.char:
        find = default_character_service.find_character
        try:
            char, _ = find(args.char, roster=args.roster)
            others = [find(name.strip(), roster=args.roster)[0] for name in args.co_char.split(",") if name.strip()]
        except FileNotFoundError as ex:
            parser.error(str(ex))
        look = char.appearance
        text = character_text(char.sdxl_positive, look.face_and_hair, look.physique, look.outfit)
        count += _show(f"{char.name} ({char.prefix})", check_character_text(text, char.gender))
        if args.pose:
            if args.pose not in db:
                parser.error(f"포즈를 찾지 못했습니다: {args.pose}")
            try:
                shown = preview(char, db[args.pose], current_checkpoint(), others)
            except ValueError as ex:
                parser.error(str(ex))
            print(f"\n긍정: {shown.positive}\n\n부정: {shown.negative}")
            for name, region in shown.regions:
                print(f"\n{name}\n  {region}")
    return 1 if count else 0


if __name__ == "__main__":
    raise SystemExit(main())
