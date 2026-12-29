"""
plepa_engine.qa_tags
프롬프트가 요구한 의상·구도와 이미지에서 감지된 태그를 비교해 '경고'만 만드는 모듈.

합격/불량(qc_passed)에는 관여하지 않습니다. 감지 모델은 로컬에 받아 둔 파일만 쓰며 스스로 내려받지 않습니다.
"""

from __future__ import annotations

import csv
import logging
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, FrozenSet, List, NamedTuple, Optional, Tuple, Union

from PIL import Image

from plepa_engine.qa_props import prop_warnings, unasked_warnings

logger = logging.getLogger(__name__)

TAGGER_REPO = "SmilingWolf/wd-swinv2-tagger-v3"
TAG_QC_ENV = "PLEPA_TAG_QC"  # "0"이면 의상·구도 검사를 끕니다.

ABSENT_BELOW = 0.10   # 기대한 태그가 모두 이 값보다 낮으면 '안 보임'
PRESENT_ABOVE = 0.50  # 반대 태그가 이 값 이상이면 '다른 것이 보임'
COLOR_OTHER_ABOVE = 0.35  # 다른 색 태그가 이 값 이상이고 기대색이 안 보이면 '색이 다름'
_NEAR_BLACK = ("grey", "blue")  # 짙은 회색·네이비는 검정과 헷갈리므로 PRESENT_ABOVE 기준을 그대로 씁니다.
FRAME_ABOVE = 0.35    # 화면에 하반신·발이 들어왔다고 볼 기준
UNDER_DRESS_ABOVE = 0.40  # 드레스 아래로 바지가 보인다고 볼 기준
GAZE_BELOW = 0.30     # 정면 시선이 이보다 낮고 다른 시선이 뚜렷할 때만 경고
GAZE_AWAY_ABOVE = 0.40
SITTING_ABOVE = 0.75  # 책상 앞에 선 모습을 앉은 것으로 오인하지 않도록 높게 잡은 기준


class Garment(NamedTuple):
    label: str
    pattern: str            # 프롬프트 구절에서 찾을 정규식
    tags: Tuple[str, ...]   # 하나라도 감지되면 '있음'
    zone: str               # upper / lower / legs / feet / dress
    color_noun: str = ""    # `black_skirt`처럼 색이 붙는 태그의 명사


_SKIRTS = ("skirt", "miniskirt", "pencil_skirt", "pleated_skirt", "long_skirt", "high-waist_skirt")
_SHOES = ("shoes", "high_heels", "boots", "loafers", "sneakers", "sandals", "knee_boots", "thigh_boots", "ankle_boots")

GARMENTS: Tuple[Garment, ...] = (
    Garment("웨딩드레스", r"wedding (dress|gown)|bridal (wedding )?gown", ("wedding_dress", "white_dress", "dress", "bride"), "dress"),
    Garment("메이드복", r"\bmaid\b(?! headdress| headband)", ("maid", "maid_apron", "maid_headdress"), "dress"),
    Garment("한푸", r"\bhanfu\b", ("hanfu", "chinese_clothes"), "dress"),
    Garment("기모노", r"\bkimono\b", ("kimono", "japanese_clothes", "yukata"), "dress"),
    Garment("치파오", r"\b(qipao|cheongsam|china dress)\b", ("china_dress", "chinese_clothes"), "dress"),
    Garment("원피스·드레스", r"\b(dress|gown)\b(?! shirt)", ("dress", "long_dress", "short_dress", "evening_gown", "sundress"), "dress", "dress"),
    Garment("가운(랩코트)", r"\blab coat\b", ("lab_coat", "white_coat", "open_coat", "coat"), "upper"),
    Garment("재킷·코트", r"\b(?<!lab )(jacket|blazer|coat|trench coat)\b", ("jacket", "blazer", "coat", "open_jacket", "open_coat", "trench_coat", "suit_jacket", "suit", "cropped_jacket", "leather_jacket"), "upper", "jacket"),
    Garment("가디건", r"\bcardigan\b", ("cardigan", "open_cardigan", "jacket"), "upper", "cardigan"),
    Garment("후드티", r"\bhoodie\b", ("hoodie", "hood"), "upper", "hoodie"),
    Garment("니트", r"\b(sweater|turtleneck|knit top|knitwear)\b", ("sweater", "turtleneck", "turtleneck_sweater", "ribbed_sweater", "ribbed_shirt"), "upper", "sweater"),
    Garment("셔츠·블라우스", r"\b(shirt|blouse)\b", ("shirt", "collared_shirt", "dress_shirt", "blouse", "white_shirt"), "upper", "shirt"),
    Garment("넥타이", r"\b(necktie|(?<!hair )tie)\b", ("necktie",), "upper", "necktie"),
    Garment("치마", r"\b(skirt|miniskirt)\b", _SKIRTS, "lower", "skirt"),
    Garment("반바지", r"\bshorts\b", ("shorts", "short_shorts", "denim_shorts"), "lower", "shorts"),
    Garment("바지", r"\b(pants|jeans|trousers|slacks)\b", ("pants", "jeans"), "lower", "pants"),
    Garment("스타킹", r"\b(pantyhose|tights|thigh-?highs?|thigh-high stockings|stockings)\b", ("pantyhose", "thighhighs"), "legs", "pantyhose"),
    Garment("신발", r"\b(heels|boots|loafers|sneakers|shoes|sandals)\b", _SHOES, "feet"),
)

_COLORS: Dict[str, str] = {
    "white": "white", "snow-white": "white", "ivory": "white", "black": "black", "red": "red", "crimson": "red",
    "blue": "blue", "navy": "blue", "green": "green", "pink": "pink", "purple": "purple", "brown": "brown",
    "grey": "grey", "gray": "grey", "yellow": "yellow", "olive": "green", "beige": "brown",
}
_COLOR_KO = {
    "white": "흰색", "black": "검은색", "red": "빨간색", "blue": "파란색", "green": "초록색", "pink": "분홍색",
    "purple": "보라색", "brown": "갈색", "grey": "회색", "yellow": "노란색",
}
_FACE_ONLY = re.compile(r"\b(face focus|eye focus|mouth focus)\b|close-up of (the )?face")
_LYING = ("lying", "on_back", "on_side", "on_stomach")
# 프롬프트가 요구한 손동작·상호작용: (경고 이름, 프롬프트 정규식, 하나라도 감지되면 되는 태그)
GESTURES: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("브이(V) 손동작", r"\b(peace sign|v sign)\b", ("v", "double_v")),
    ("손하트", r"\bheart hands\b", ("heart_hands", "heart_hands_duo")),
    ("손 흔들기", r"\bwaving\b", ("waving", "hand_up", "arm_up", "arms_up")),
    ("윙크", r"\bwink\b", ("one_eye_closed",)),
    ("허리에 손", r"\bhand on hip\b", ("hand_on_own_hip", "hands_on_own_hips")),
    ("혀 내밀기", r"\btongue out\b", ("tongue_out", "tongue")),
    ("눈물", r"\btears\b", ("tears", "crying", "crying_with_eyes_open", "teardrop")),
    ("부케", r"\bbouquet\b", ("bouquet", "holding_bouquet")),
    ("손잡기", r"\bholding hands\b|holding viewer's hand", ("holding_hands",)),
    ("머리 쓰다듬기", r"\bpatting head\b", ("headpat", "hand_on_another's_head")),
    ("공주님 안기", r"\bprincess carry\b", ("princess_carry", "carrying", "carrying_person")),
    ("백허그", r"\bback hug\b|\bhug from behind\b", ("hug_from_behind", "hug")),
    ("입맞춤", r"\bkiss\b", ("kiss", "imminent_kiss")),
    ("총", r"\b(handgun|pistol)\b", ("handgun", "gun", "holding_gun", "weapon")),
)
_BLUE_SCENE = re.compile(r"\b(night|neon|moonlight|ocean|underwater|aquarium|blue (?:hour|theme|background))\b")
BLUE_PIXELS_ABOVE = 0.70  # 화면의 이 비율 이상이 푸르고
BLUE_LAB_BELOW = -12.0    # 평균 색(LAB b*)도 이만큼 푸르면 '푸른 색 쏠림'

_AWAY = ("looking_ahead", "looking_afar", "looking_to_the_side", "looking_down", "looking_up", "facing_away", "closed_eyes")


# ── 프롬프트 해석 ────────────────────────────────────────────────────────────

def split_phrases(prompt: str) -> List[str]:
    """가중치·괄호·BREAK를 걷어내고 쉼표 단위 구절로 나눕니다."""
    text = re.sub(r"\bBREAK\b", ",", prompt or "").lower()
    text = re.sub(r":\s*\d+(\.\d+)?", "", text)
    text = re.sub(r"[()\[\]{}]", " ", text)
    return [re.sub(r"\s+", " ", p).strip() for p in text.split(",") if p.strip()]


def _color_before(phrase: str, position: int) -> Optional[str]:
    """옷 이름 바로 앞쪽에서 가장 가까운 색을 찾습니다."""
    found = [w for w in re.findall(r"[a-z-]+", phrase[:position]) if w in _COLORS]
    return _COLORS[found[-1]] if found else None


def expected_garments(phrases: List[str]) -> List[Tuple[Garment, Optional[str]]]:
    """프롬프트가 요구하는 옷과 색. 한 벌 옷이 있으면 상·하의 요구는 무시합니다."""
    found: Dict[str, Tuple[Garment, Optional[str]]] = {}
    for phrase in phrases:
        if re.search(r"\bdress code\b|\bno (?:shirt|dress|skirt|shoes)\b", phrase):
            continue
        for garment in GARMENTS:
            match = re.search(garment.pattern, phrase)
            if not match:
                continue
            color = _color_before(phrase, match.start()) if garment.color_noun else None
            if garment.label not in found or (found[garment.label][1] is None and color):
                found[garment.label] = (garment, color)
    result = list(found.values())
    dresses = [g for g, _ in result if g.zone == "dress"]
    if not dresses:
        return result
    main = dresses[0].label  # GARMENTS 순서가 아니라 먼저 나온 요구를 우선
    return [(g, c) for g, c in result if g.label == main or (g.label in ("스타킹",) and main == "메이드복")]


# ── 비교 ────────────────────────────────────────────────────────────────────

def _best(tags: Dict[str, float], names: Any) -> float:
    return max((tags.get(n, 0.0) for n in names), default=0.0)


def _visible_zones(tags: Dict[str, float], phrases: List[str]) -> FrozenSet[str]:
    """이미지에서 실제로 보이는 부위만 검사 대상으로 삼습니다."""
    if any(_FACE_ONLY.search(p) for p in phrases) or tags.get("portrait", 0.0) >= PRESENT_ABOVE:
        return frozenset()
    zones = {"upper", "dress"}
    full, cowboy = tags.get("full_body", 0.0), tags.get("cowboy_shot", 0.0)
    framed = max(full, cowboy) >= FRAME_ABOVE and tags.get("upper_body", 0.0) < max(full, cowboy)
    # 허리선만 걸친 상반신 컷에서 하의·스타킹이 '안 보임'으로 잡히지 않게 한다.
    if framed or _best(tags, ("skirt", "shorts")) >= PRESENT_ABOVE:
        zones.add("lower")
    if framed:
        zones.add("legs")
    if full >= PRESENT_ABOVE:
        zones.add("feet")
    return frozenset(zones)


def _garment_warnings(tags: Dict[str, float], phrases: List[str]) -> List[str]:
    zones = _visible_zones(tags, phrases)
    warnings: List[str] = []
    expected = expected_garments(phrases)
    if any(g.zone == "dress" for g, _ in expected) and tags.get("pants", 0.0) >= UNDER_DRESS_ABOVE:
        warnings.append("의상: 드레스 아래로 바지가 보임")
    for garment, color in expected:
        if garment.zone not in zones:
            continue
        color_tags = tuple(f"{c}_{garment.color_noun}" for c in _COLOR_KO) if garment.color_noun else ()
        if _best(tags, garment.tags + color_tags) < ABSENT_BELOW:
            warnings.append(f"의상: {garment.label} 안 보임")
            continue
        if not color:
            continue
        wanted = tags.get(f"{color}_{garment.color_noun}", 0.0)
        other, score = max(
            ((c, tags.get(f"{c}_{garment.color_noun}", 0.0)) for c in _COLOR_KO if c != color), key=lambda x: x[1],
        )
        limit = PRESENT_ABOVE if color in _NEAR_BLACK and other == "black" else COLOR_OTHER_ABOVE
        if wanted < ABSENT_BELOW and score >= limit:
            warnings.append(f"의상: {garment.label} 색이 {_COLOR_KO[color]}이 아니라 {_COLOR_KO[other]}으로 보임")
    return warnings


def color_mismatches(warnings: Optional[List[str]]) -> List[str]:
    """경고 중 옷 색이 설정과 다른 것만 고릅니다 (자동 재생성 대상)."""
    return [w for w in warnings or [] if w.startswith("의상: ") and " 색이 " in w]


def redo_warnings(warnings: Optional[List[str]]) -> List[str]:
    """경고 중 다시 뽑을 만한 것: 옷 색 차이, 손에 없는 소품, 시키지 않은 것, 뒷모습 실패."""
    return color_mismatches(warnings) + [w for w in warnings or [] if w.startswith(("소품: ", "예상 밖: ", "구도: 뒤돌아보는"))]


def _pose_warnings(tags: Dict[str, float], phrases: List[str]) -> List[str]:
    text = ", ".join(phrases)

    def asked(pattern: str) -> bool:
        return re.search(pattern, text) is not None

    warnings: List[str] = []
    lying, sitting, standing = _best(tags, _LYING), tags.get("sitting", 0.0), tags.get("standing", 0.0)
    if asked(r"\b(sitting|seated)\b") and not asked(r"\bstanding\b"):
        if (sitting < ABSENT_BELOW and max(standing, lying) >= FRAME_ABOVE) or (sitting < 0.30 and lying >= 0.60):
            warnings.append("구도: 앉은 자세가 아님")
    elif asked(r"\bstanding\b") and not asked(r"\b(sitting|seated|lying|kneeling)\b"):
        if max(sitting, lying) >= SITTING_ABOVE and standing < FRAME_ABOVE:
            warnings.append("구도: 서 있는 자세가 아님")
    elif asked(r"\blying\b") and lying < ABSENT_BELOW and max(sitting, standing) >= FRAME_ABOVE:
        warnings.append("구도: 누운 자세가 아님")

    eyes_free = asked(r"closed eyes|looking (away|down|aside|to the side)|sideways glance|\^_\^|wink|one eye closed")
    if asked(r"\blooking (back )?at viewer\b") and not eyes_free:
        if tags.get("looking_at_viewer", 0.0) < GAZE_BELOW and _best(tags, _AWAY) >= GAZE_AWAY_ABOVE:
            warnings.append("구도: 정면(보는 사람)을 바라보지 않음")
    if asked(r"looking back|from behind|back view"):
        if _best(tags, ("looking_back", "from_behind", "facing_away")) < ABSENT_BELOW:
            warnings.append("구도: 뒤돌아보는 모습이 아님")
    if asked(r"\b(crossed arms|arms crossed)\b") and tags.get("crossed_arms", 0.0) < ABSENT_BELOW:
        warnings.append("구도: 팔짱을 끼지 않음")
    return warnings


def _gesture_warnings(tags: Dict[str, float], phrases: List[str]) -> List[str]:
    """요구한 손동작·상호작용이 전혀 감지되지 않으면 경고합니다 (2인 장면에서도 검사)."""
    text = ", ".join(phrases)
    return [
        f"동작: {label} 안 보임" for label, pattern, names in GESTURES
        if re.search(pattern, text) and _best(tags, names) < ABSENT_BELOW
    ]


def find_color_cast(image: Image.Image, prompt: str) -> List[str]:
    """밤 장면이 아닌데 화면 전체가 푸르게 물든 이미지를 찾습니다."""
    import numpy as np

    if _BLUE_SCENE.search(", ".join(split_phrases(prompt))):
        return []
    small = image.convert("RGB").resize((104, 152))
    hsv = np.asarray(small.convert("HSV")).astype(int)
    blue = ((hsv[..., 0] > 125) & (hsv[..., 0] < 175) & (hsv[..., 1] > 25)).mean()
    lab_b = np.asarray(small.convert("LAB")).astype(int)[..., 2]
    lab_b = np.where(lab_b > 127, lab_b - 256, lab_b).mean()
    return ["색: 화면 전체가 푸르게 치우침"] if blue >= BLUE_PIXELS_ABOVE and lab_b <= BLUE_LAB_BELOW else []


def compare_tags(
    tags: Dict[str, float],
    prompt: str,
    two_person: bool = False,
    skip_garments: bool = False,
) -> List[str]:
    """감지 태그와 프롬프트를 비교해 경고 문구 목록을 돌려줍니다 (문제없으면 빈 목록)."""
    phrases = split_phrases(prompt)
    # 2인 장면은 누구의 자세인지 구분할 수 없어 자세·시선은 보지 않습니다.
    # 탈의·성인 대역은 의상 누락 오탐을 피하기 위해 의상 검사만 생략하고 구도·동작 경고는 유지합니다.
    return (
        ([] if skip_garments else _garment_warnings(tags, phrases))
        + ([] if two_person else _pose_warnings(tags, phrases))
        + _gesture_warnings(tags, phrases)
        + ([] if two_person or skip_garments else prop_warnings(tags, phrases) + unasked_warnings(tags, phrases))
    )


# ── 감지 모델 ────────────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _load_tagger() -> Tuple[Any, List[str]]:
    """받아 둔 모델만 엽니다(local_files_only). 없으면 예외."""
    import onnxruntime as ort
    from huggingface_hub import hf_hub_download

    model = hf_hub_download(TAGGER_REPO, "model.onnx", local_files_only=True)
    labels = hf_hub_download(TAGGER_REPO, "selected_tags.csv", local_files_only=True)
    with open(labels, encoding="utf-8") as fh:
        names = [row["name"] for row in csv.DictReader(fh)]
    options = ort.SessionOptions()
    options.intra_op_num_threads = max(2, (os.cpu_count() or 4) - 2)
    return ort.InferenceSession(model, options, providers=["CPUExecutionProvider"]), names


def read_tags(image: Union[Path, str, Image.Image]) -> Dict[str, float]:
    """이미지에서 태그별 확률(0~1)을 읽습니다."""
    import numpy as np

    if isinstance(image, Image.Image):
        rgb = image.convert("RGB")
    else:
        with Image.open(str(image)) as raw:
            rgb = raw.convert("RGB")
    session, names = _load_tagger()
    size = session.get_inputs()[0].shape[1]
    side = max(rgb.size)
    canvas = Image.new("RGB", (side, side), (255, 255, 255))
    canvas.paste(rgb, ((side - rgb.width) // 2, (side - rgb.height) // 2))
    array = np.asarray(canvas.resize((size, size), Image.Resampling.BICUBIC), dtype=np.float32)[:, :, ::-1]
    scores = session.run(None, {session.get_inputs()[0].name: array[None, ...]})[0][0]
    return {name: float(score) for name, score in zip(names, scores)}


_reported_errors: set = set()


def find_tag_warnings(
    image: Union[Path, str],
    prompt: str,
    two_person: bool = False,
    skip_garments: bool = False,
) -> Optional[List[str]]:
    """의상·구도 경고 목록. 검사하지 못했으면 None (생성은 계속됩니다)."""
    if os.environ.get(TAG_QC_ENV, "1") == "0":
        return None
    try:
        with Image.open(str(image)) as raw:
            rgb = raw.convert("RGB")
        return compare_tags(read_tags(rgb), prompt, two_person=two_person, skip_garments=skip_garments) + find_color_cast(rgb, prompt)
    except Exception as exc:
        key = type(exc).__name__
        if key not in _reported_errors:
            _reported_errors.add(key)
            logger.warning("[의상·구도 검사 생략] %s: %s", key, exc)
        return None
