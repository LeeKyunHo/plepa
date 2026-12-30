"""
plepa_engine.anima_prompt_rules
캐릭터 문구와 포즈 문구에서 피할 말을 찾습니다. 시험에서 문제가 된 말만 넣습니다.

설명은 docs/애니마/캐릭터_조립법.md와 docs/애니마/포즈_제작법.md에 있습니다. 규칙을 더하면 두 문서의 표에도 적습니다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, List, Tuple

from plepa_engine.anima_worlds import WORLD_FLAG

QUALITY_BREAK = " BREAK "


@dataclass(frozen=True)
class Rule:
    word: str  # 문서 표에 적는 대표 낱말
    pattern: str
    reason: str
    fix: str


CHARACTER_RULES: Tuple[Rule, ...] = (
    Rule("pale skin", r"\bpale skin\b", "창백하게 나옵니다", "하얀 피부는 피부색을 적지 않으면 됩니다"),
    Rule("warm skin", r"\bwarm skin\b(?! tone)", "이름과 달리 태닝에 가까워집니다", "`fair skin, warm skin tone`"),
    Rule("gyaru", r"\bgyaru\b", "머리 모양과 손동작까지 바뀝니다", "색만 원하면 `tan`"),
    Rule("wet skin", r"\bwet skin\b", "배경이 비 오는 풍경으로 바뀌고 옷에 얼룩이 생깁니다", "기본 광택을 그대로 씁니다"),
    Rule("hourglass figure", r"\bhourglass\b", "엔진이 빼는 말이라 효과가 없습니다", "`large breasts, narrow waist, wide hips`"),
    Rule("long slender limbs", r"\blong slender limbs\b", "팔다리가 지나치게 길어집니다", "`balanced body proportions`"),
    Rule("teenage", r"\b(?:teenage|teen|young girl|loli|child)\b", "성인 캐릭터만 만듭니다", "`adult woman`, `adult man`"),
    Rule("smile", r"\b(?:smil\w+|smile|expressionless|angry|crying|blush\w*)\b", "포즈가 넣는 표정과 부딪힙니다", "표정은 포즈에 맡깁니다"),
    Rule("looking at viewer", r"\blooking (?:at|away|back|down|up)\b", "포즈가 넣는 시선과 부딪힙니다", "시선은 포즈에 맡깁니다"),
    Rule("standing", r"\b(?:standing|sitting|kneeling|lying|full body|cowboy shot|upper body|close-up)\b",
         "포즈가 넣는 자세와 구도에 부딪힙니다", "자세와 구도는 포즈에 맡깁니다"),
    Rule("indoors", r"\b(?:indoors|outdoors|background|bedroom|cafe|street)\b", "포즈나 배경 설정과 부딪힙니다", "장소는 배경 칸에 적습니다"),
    Rule("oversized shirt", r"\boversized shirt\b", "티셔츠로 나옵니다", "`oversized white dress shirt, buttoned shirt`"),
    Rule("(…:1.3)", r":\s*(?:1\.[3-9]\d*|[2-9](?:\.\d+)?)\s*\)", "세게 적어도 나아지지 않습니다", "숫자를 빼고 뜻이 가까운 낱말을 하나 더합니다"),
)
OTOKONOKO_RULE = Rule("large breasts", r"(?<!no )\b(?:large|huge|medium|big) breasts\b|\bwide hips\b", "오토코노코의 가슴과 골반이 커집니다", "`flat chest`")

SOLO_POSE_RULES: Tuple[Rule, ...] = (
    Rule("hug", r"\b(?:hug\w*|carry\w*|grab\w*|kiss\w*|partner)\b", "엔진이 두 사람 장면으로 읽고 상대를 넣습니다",
         "`arms wrapped around own body`처럼 자기 몸의 동작으로 적습니다"),
    Rule("shirt", r"\b(?:shirt|dress|skirt|coat|jacket|cardigan|hanbok|armor)\b", "입지 않은 옷이 생깁니다", "옷은 캐릭터 설정에 맡깁니다"),
    Rule("1girl", r"\b(?:1girl|1boy|2girls|2boys|breasts?)\b", "사람과 몸은 캐릭터 설정이 정합니다", "빼고 동작만 적습니다"),
    Rule("sad smile", r"\bsad smile\b", "눈물과 슬픔이 약해집니다", "웃음을 빼고 `crying`이나 `sad`만 적습니다"),
    Rule("cold gaze", r"\bcold gaze\b", "입김이 나옵니다", "`expressionless, indifferent`"),
    Rule("striped light on face", r"\bstriped light on face\b", "뺨에 흰 얼룩이 생깁니다", "빼고 `soft light on face`"),
)
WORLD_RULE = Rule("simple background", r"\bsimple background\b", "세계관 장소와 부딪힙니다", "빼고 장소는 `places`에 적습니다")


def _find(rules: Tuple[Rule, ...], text: str) -> List[str]:
    notes = []
    for rule in rules:
        hit = re.search(rule.pattern, text or "", re.IGNORECASE)
        if hit:
            notes.append(f"'{hit.group(0).strip()}': {rule.reason}. 대신 {rule.fix}")
    return notes


def character_text(positive: str, face: str = "", physique: str = "", outfit: str = "") -> str:
    """그림에 실제로 들어가는 캐릭터 문구. `sdxl_positive`가 있으면 외형 칸은 쓰이지 않습니다."""
    if (positive or "").strip():
        return positive.split(QUALITY_BREAK, 1)[-1]
    return ", ".join(t.strip(" ,") for t in (face, physique, outfit) if t and t.strip(" ,"))


def check_character_text(text: str, gender: str = "female") -> List[str]:
    rules = CHARACTER_RULES + ((OTOKONOKO_RULE,) if gender == "otokonoko" else ())
    notes = _find(rules, text)
    if re.search(r"\b(?:tan|tanned skin|dark tan)\b", text, re.IGNORECASE):
        notes.append("'tan': 기본 광택과 만나면 더 진하게 탑니다. U01로 뺨 색을 먼저 확인합니다")
    if "hair" not in text.lower():
        notes.append("머리 문구가 없습니다. 길이, 색, 모양을 모두 적어야 여러 장에서 같습니다")
    elif not re.search(r"\beyes\b", text, re.IGNORECASE):
        notes.append("눈 색이 없습니다. 장마다 달라질 수 있습니다")
    return notes


def check_pose(pose: Any) -> List[str]:
    """1인 애니마 포즈의 문구를 점검합니다. 2~3인 포즈는 사람 문구가 필요하므로 보지 않습니다."""
    flags = getattr(pose, "flags", None) or {}
    if flags.get("multi_char"):
        return []
    in_world = bool(flags.get(WORLD_FLAG))
    notes = _find(SOLO_POSE_RULES + ((WORLD_RULE,) if in_world else ()), pose.prompt)
    if not in_world and pose.is_two_person and not notes:
        notes.append("엔진이 두 사람 장면으로 읽습니다. 다른 사람을 뜻하는 말을 뺍니다")
    if len(flags.get("scenes") or ()) < 2:
        notes.append("어울리는 장면이 두 개보다 적습니다")
    return notes


_PEOPLE = {
    "female": "1girl, solo, adult woman", "male": "1boy, solo, adult man", "otokonoko": "1boy, solo, adult, otokonoko, flat chest",
}


def build_character_prompt(gender: str, face: str, physique: str, outfit: str) -> str:
    """외형 칸으로 캐릭터 문구를 만듭니다. 순서는 사람 → 머리·눈 → 피부·몸매 → 옷이고, 겹친 낱말은 한 번만 적습니다."""
    seen, tags = set(), []
    for tag in ", ".join([_PEOPLE.get(gender, _PEOPLE["female"]), face or "", physique or "", outfit or ""]).split(","):
        tag = tag.strip()
        if tag and tag.lower() not in seen:
            seen.add(tag.lower())
            tags.append(tag)
    return f"masterpiece, best quality{QUALITY_BREAK}{', '.join(tags)}"
