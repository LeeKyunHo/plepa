"""
projects/spy/pack_sources/build_all_sources.py
스파이_포즈_설계서_v1.2.md 기준으로 pack_sources/ 8개 JSON 파트와
rebuild_v1.py를 생성하고 data/pose_packs/spy_noir/v1.json을 빌드한다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List

OUT_DIR = Path(__file__).resolve().parent
ROOT_DIR = OUT_DIR.parent.parent.parent

FEMALE_CHARS = ["dom", "chl", "kzk", "vic", "viv", "cla", "scl"]
OTO_CHARS = ["evl", "srh", "rvn"]
ALL_NO_RVN = [c for c in FEMALE_CHARS + OTO_CHARS if c != "rvn"]

BASE_NEG = (
    "(extra hands, extra arms, fused fingers:1.15), "
    "(human shadow, silhouette, person in background, multiple girls:1.2), "
    "(speech bubble, spoken symbol, emoji, text, lettering:1.2), "
    "(cyan tint, teal tint, orange tint, sepia, orange skin:1.2), "
    "(smartphone, modern car, glass skyscraper, led sign:1.2)"
)
NO_WEAPON_NEG = BASE_NEG + ", (holding gun, holding weapon, knife:1.2)"
# 누운 자세 포즈가 앉은 자세로 그려지는 것을 막는 부정 태그 (335, 374)
LYING_NEG = "(sitting, kneeling, standing, upright torso:1.2)"
PROP_NEG = "(from above, high angle, chibi, short legs, big head, wide body:1.2), (cropped head:1.15)"
MALE_SHADOW_POS = (
    "back of dark-haired male head facing viewer, male head turned away from camera, "
    "shaded upper male face, shadow over male eyes, eyes obscured by shadow, no visible male eyes"
)
MALE_FACE_NEG = (
    "(detailed male face, visible male eyes, detailed male eyes, visible male pupils, "
    "male eye, male side profile, male profile face, sideways male head, handsome male face, "
    "attractive male face, expressive male face, silver-haired male, blonde male, "
    "bald male, faceless male mannequin:1.25)"
)
NOIR_PARTNER_NEG = (
    "(shirtless male, bare male chest, naked male torso, exposed male buttocks, "
    "male armor, fantasy clothes, medieval tunic, modern hoodie:1.25)"
)
SPLIT_NEG = (
    "(split screen, multiple views, 2koma, two panels, comic panel, diptych, "
    "side-by-side, inset, cutaway, multiple girls, clone:1.25)"
)
OTO_SAFE_NEG = (
    "(large breasts, huge breasts, paizuri, female genitalia, vagina, pussy:1.25)"
)


def make_pose(
    label: str,
    group: str,
    prompt: str,
    outfit: str,
    bg_id: str,
    scene: str = "daily",
    people: str = "solo",
    censor: str = "none",
    neg: str = "",
    orientation: str = "portrait",
    stability: str = "stable",
    mob_tier: int | None = None,
    partner_pos: str | None = None,
    mob_shadow: bool | None = None,
    characters: List[str] | None = None,
) -> Dict[str, Any]:
    entry: Dict[str, Any] = {
        "label": label,
        "group": group,
        "prompt": prompt,
        "negative_add": neg or (NO_WEAPON_NEG + ", " + PROP_NEG),
        "outfit": outfit,
        "scene": scene,
        "people": people,
        "background": "always",
        "background_id": bg_id,
        "orientation": orientation,
        "censor": censor,
        "stability": stability,
    }
    if mob_tier is not None:
        entry["mob_tier"] = mob_tier
    if partner_pos is not None:
        entry["partner_pos"] = partner_pos
    if mob_shadow is not None:
        entry["mob_shadow"] = mob_shadow
    if characters is not None:
        entry["characters"] = characters
    return entry


def shot_tag(code_type: str) -> str:
    if code_type == "전":
        return "full body, standing, eye level, straight-on, (tall, slender proportions:1.1)"
    if code_type == "전(좌)":
        return "full body, seated, eye level, three-quarter view, (tall, slender proportions:1.1)"
    if code_type == "무릎 위(좌)":
        return "cowboy shot, seated, eye level, three-quarter view"
    if code_type == "상":
        return "upper body portrait, close-up, eye level"
    return "(cowboy shot:1.15), standing, eye level, three-quarter view, (tall, slender proportions:1.1)"


def build_meta() -> Dict[str, Any]:
    return {
        "pack": "spy_noir",
        "version": 1,
        "description": (
            "1968 벨모어 느와르 첩보 팩 v1.2 (241종: 위장 30 · 작전 30 · 사복 30 · "
            "인물전용 80 · 특별의상 9 · 성인공용 10 · 여성전용H 26 · 오토코노코전용H 26). "
            "여성 7인 143장 + 오토코노코 3인(evl/srh 143장, rvn 140장) = 총 1,427조합."
        ),
        "outfit_slots": ["cover", "field", "safehouse"],
        "generation": {
            "portrait": [832, 1216],
            "landscape": [1216, 832],
        },
        "backgrounds": {
            "lounge_night": "1960s luxury cocktail lounge interior at night, dark walnut panel walls, dark leather lounge sofas and distant bar shelves in background, brass wall lamps, softly blurred background, dim warm lamplight",
            "rain_street": "1960s European port city back street at night, wet cobblestone, brick buildings, glowing vintage street lamps, light mist, natural colors",
            "safehouse_room": "cozy 1960s apartment bedroom and study, old wooden desk, warm desk lamp, bookshelf, curtained window, bed with cream linen, soft warm light",
            "safehouse_bath": "1960s vintage tiled bathroom interior, porcelain clawfoot bathtub with warm steaming water, brass faucets, soft warm wall lamp, light steam",
            "bureau_command": "1960s government security bureau office, heavy oak desk, green banker lamp, tall filing cabinets, frosted glass door, cool neutral light",
            "archive": "1960s classified document archive room, tall wooden bookshelves packed with folders, microfilm desk lamp, quiet dim warm light",
            "foggy_dock": "1960s foggy harbor pier at night, wooden crates, moored cargo ship silhouette in mist, vintage street lamps, dramatic atmospheric light",
            "red_lantern": "1960s dim vintage cocktail bar interior, dark mahogany bar counter, warm red and amber glass lanterns, liquor shelves, classic jukebox",
            "hotel_gala": "1960s grand hotel ballroom gala, crystal chandeliers, marble staircase, velvet drapes, softly blurred black-tie crowd in background, warm golden light",
            "hotel_blackout": "1960s grand hotel ballroom during power outage, dim flickering candlelight on dark marble floor, deep shadows, dramatic noir lighting",
            "funeral_chapel": "1960s rainy stone chapel courtyard, overcast grey sky, iron fence, stone steps, somber atmospheric light, neutral tones",
            "smuggle_tunnel": "old damp underground brick smuggling tunnel, arched stone ceiling, narrow steps, flickering lantern light, shallow puddles",
            "evidence_room": "1960s police evidence storage room, metal shelving racks with cardboard boxes and sealed folders, overhead pendant lamp",
            "warehouse_basement": "dim harbor warehouse basement, concrete pillars, wooden crates, single hanging bulb light, gritty atmospheric shadows",
            "attic_hideout": "small 1960s attic hideout room, slanted wooden ceiling, vintage radio desk, single warm lamp, small dormer window at night",
            "embassy_lounge": "1960s diplomatic reception lounge, parquet floor, velvet armchairs, arched windows, chandeliers, refined warm lighting",
            "supplier_shop": "1960s apothecary and chemical supply shop interior, wooden shelves with glass reagent bottles, brass scale on counter, dim warm light",
        },
    }


def build_common_90() -> tuple[Dict[str, Any], Dict[str, Any], Dict[str, Any]]:
    cover_specs = [
        ("001", "기준컷_전신", "전", "looking at viewer, calm alluring expression, closed mouth, relaxed arms at sides"),
        ("002", "기본", "허", "looking at viewer, neutral composed expression, closed mouth"),
        ("003", "미소", "허", "looking at viewer, subtle poised social smile, gentle eyes"),
        ("004", "차분", "허", "looking slightly down, hands clasped gracefully in front, serene expression"),
        ("005", "경계", "허", "body angled half away, glancing sharply at viewer, wary eyes"),
        ("006", "의심", "상", "head slightly tilted, narrowed eyes, skeptical gaze"),
        ("007", "도발", "허", "chin slightly raised, one-sided smirk, confident alluring gaze"),
        ("008", "윙크", "상", "playful wink, one eye closed, index finger near lips, light smile"),
        ("009", "수줍", "상", "shy averted gaze, faint blush on cheeks and ears, lips softly closed"),
        ("010", "당황", "허", "wide surprised eyes, hands lifted near chest, startled expression"),
        ("011", "분노", "허", "clenched fists at sides, furrowed brows, stern jaw, intense glare"),
        ("012", "한숨", "상", "eyes closed, head bowed slightly, exhaling soft sigh, weary expression"),
        ("013", "안도", "허", "relaxed shoulders, soft relieved smile, exhaling calmly"),
        ("014", "자신감", "허", "one hand on hip, confident smile, direct gaze at viewer"),
        ("015", "웃음", "허", "laughing warmly, eyes happily narrowed, relaxed posture"),
        ("016", "냉소", "상", "cold smile without warmth in eyes, detached gaze"),
        ("017", "시선_유혹", "허", "(from behind, looking back:1.15), back turned to viewer, face turned over shoulder, long lingering alluring gaze, slightly parted lips"),
        ("018", "속삭임", "상", "leaning slightly forward, hand gently near mouth, whispering secretive expression"),
        ("019", "바_대기", "허", "leaning elbow casually on wooden bar counter, empty hands, relaxed gaze", "red_lantern"),
        ("020", "손님_맞이_인사", "허", "slight graceful bow, one hand extended warmly welcoming, gentle smile"),
        ("021", "엿듣기", "허", "leaning ear lightly near wall, glancing sideways alertly, hushed expression"),
        ("022", "쪽지_건네기", "허", "(holding small white paper note:1.1), subtle discreet smile"),
        ("023", "돌아보기", "허", "mid-stride turning head over shoulder, quiet mysterious gaze"),
        ("024", "벽에_기대_관찰", "전", "leaning one shoulder casually against wood-paneled wall, observing room calmly"),
        ("025", "계단_내려오기", "전", "descending ornate wooden staircase, one hand resting on railing, poised look"),
        ("026", "손목_매만지기", "허", "lightly touching own wrist with other hand, composed gaze"),
        ("027", "춤_신청", "허", "gracefully extending one hand forward toward viewer, inviting warm smile"),
        ("028", "다리_꼬고_앉기", "전(좌)", "sitting on velvet armchair with legs crossed, leaning back gracefully, poised gaze"),
        ("029", "눈물_참는_미소", "상", "bittersweet smile holding back tears, glistening moist eyes"),
        ("030", "입가_가리고_웃음", "상", "covering mouth delicately with back of hand, amused eyes smiling"),
    ]
    field_specs = [
        ("101", "기준컷_전신", "전", "looking at viewer, serious composed expression, confident posture"),
        ("102", "브리핑", "허", "(holding sheet of paper in one hand:1.1), calm explaining expression", "bureau_command"),
        ("103", "출발_깃_세우기", "허", "adjusting coat collar with one hand, determined forward gaze"),
        ("104", "모퉁이_경계", "허", "pressed back against brick corner wall, peeking cautiously sideways"),
        ("105", "숨죽임", "상", "pressing hand gently over mouth, holding breath, alert wide eyes"),
        ("106", "단서_발견_쪼그려앉기", "전(좌)", "crouching low examining cobblestone ground closely, focused gaze"),
        ("107", "서류_열람", "허", "(reading sheet of paper held in both hands:1.1), focused expression", "evidence_room"),
        ("108", "귀_기울여_집중", "허", "(hand to own ear, listening gesture:1.2), vigilant eyes"),
        ("109", "미행_확인", "허", "walking briskly, glancing sharply back over shoulder into mist"),
        ("110", "달리기", "허", "running forward urgently, coat fluttering in motion, determined face"),
        ("111", "자물쇠_따기", "허", "leaning close beside wooden door handle, concentrating intently with one hand"),
        ("112", "협상_팔짱", "허", "arms crossed firmly over chest, calm unyielding gaze", "red_lantern"),
        ("113", "충격", "허", "frozen in shock, eyes wide, slightly parted lips, tense posture"),
        ("114", "등_벽에_붙고_위기", "허", "back pressed tightly against dark alley wall, catching breath tensely"),
        ("115", "피격_어깨_움켜쥠", "허", "leaning forward gripping injured shoulder in pain, gritted teeth, slight torn clothes"),
        ("116", "부상_주저앉음", "전(좌)", "slumped seated against warehouse wall, breathing heavily, pained expression", "warehouse_basement"),
        ("117", "부축_팔_내밀기", "허", "reaching arm out forward toward viewer to support someone, worried gaze"),
        ("118", "구출_손_내밀기", "허", "reaching hand downward earnestly to pull viewer up, reassuring intense gaze", "warehouse_basement"),
        ("119", "승리_안도", "허", "brushing damp hair back from forehead, relieved confident smile"),
        ("120", "빗속_회수", "허", "(holding white envelope against chest:1.1), light mist, guarded relief"),
        ("121", "전술_결의", "상", "lips pressed firmly, determined focused eyes staring forward"),
        ("122", "탁자_짚고_분석", "허", "one hand resting on table, leaning slightly forward, analytical expression", "bureau_command"),
        ("123", "멈춰_손신호", "허", "raising flat palm forward in silent halt signal, sharp watchful eyes"),
        ("124", "몸_낮춰_경계", "허", "(leaning forward, fighting stance:1.15), clenched fists, intense cautious gaze", "foggy_dock"),
        ("125", "코트_안_손", "허", "one hand tucked discreetly inside coat jacket, cool intimidating glare"),
        ("126", "탈출_숨고르기", "상", "leaning slightly forward catching breath, faint sweat on cheek, alert eyes"),
        ("127", "창가_밖_살피기", "허", "standing beside window, looking cautiously outside, sideways glance", "safehouse_room"),
        ("128", "손_반쯤_들고_침착", "허", "hands raised calmly to shoulder height, sharp calculating eyes"),
        ("129", "기진맥진_기대앉기", "전(좌)", "sitting slumped against wooden crate, head tilted back exhausted, eyes half-closed", "warehouse_basement"),
        ("130", "비_맞으며_올려다봄", "허", "looking up softly toward night sky under light mist, quiet contemplative face"),
    ]
    safe_specs = [
        ("201", "기준컷_전신", "전", "looking at viewer, relaxed soft smile, slight blush, comfortable posture"),
        ("202", "편안한_미소", "허", "relaxed warm smile, softened gaze, at ease"),
        ("203", "기지개", "허", "stretching both arms overhead in morning light, refreshed sleepy smile"),
        ("204", "나른한_눈빛", "상", "half-lidded languid eyes, faint blush, soft inviting gaze"),
        ("205", "하품", "상", "covering small yawn delicately with hand, sleepy teary eyes"),
        ("206", "붉어진_뺨", "상", "flushed rosy cheeks, looking slightly away shyly, soft parted lips"),
        ("207", "진지한_고백", "허", "hands clasped gently against chest, earnest heartfelt gaze at viewer"),
        ("208", "슬픔", "상", "eyes lowered sadly, biting lower lip gently, quiet sorrow"),
        ("209", "눈물", "상", "tears gently streaming down cheeks, trembling lips, vulnerable gaze"),
        ("210", "위로_손_내밀기", "허", "palm extended gently upward toward viewer, comforting warm eyes"),
        ("211", "장난", "허", "playful small wink, sticking tongue out slightly, teasing smile"),
        ("212", "질투_볼부풀림", "상", "pouting cheeks lightly, side-eye glare, cute annoyed expression"),
        ("213", "침대_걸터앉기", "전(좌)", "sitting gracefully on edge of bed, hands resting on knees, soft warm gaze"),
        ("214", "젖은머리_쓸어넘기기", "허", "slightly damp hair, running one hand through hair, relaxed gentle smile", "safehouse_bath"),
        ("215", "기대감", "허", "hands loosely clasped together near chin, sparkling hopeful eyes, bright smile"),
        ("216", "머그잔_두손", "허", "holding warm ceramic mug with both hands, soft rising steam, gentle morning smile"),
        ("217", "창가_빗소리", "허", "leaning lightly against curtained window frame looking out at rain, quiet mood"),
        ("218", "소파_무릎안기", "전(좌)", "sitting curled on vintage armchair hugging knees gently, vulnerable soft gaze"),
        ("219", "소매_걷기", "허", "rolling up one sleeve with other hand, domestic warm smile"),
        ("220", "턱_괴고_아침", "상", "seated at table, chin resting on one hand, calm relaxed morning expression"),
        ("221", "붕대_감은_팔", "허", "clean white bandage wrapped neatly around forearm, reassuring faint smile"),
        ("222", "옆자리_툭툭", "전(좌)", "sitting on edge of bed tapping spot beside her invitingly, gentle smile"),
        ("223", "소파_잠듦", "전(좌)", "sleeping peacefully curled on vintage sofa under soft knit blanket"),
        ("224", "헝클어진_아침인사", "허", "slightly messy bed hair, rubbing eye while waving lightly, sleepy smile"),
        ("225", "토라짐", "허", "arms crossed looking stubbornly sideways, faint blush, pouting"),
        ("226", "고개숙여_감사", "허", "bowing head slightly with sincere grateful smile, soft eyes"),
        ("227", "망설임", "상", "lips parted about to speak, eyes hesitating downward, nervous blush"),
        ("228", "고개_기울여_경청", "허", "head tilted slightly, one hand near ear, quiet attentive look"),
        ("229", "눈감고_음악감상", "허", "eyes closed, head tilted slightly, listening to music, calm relaxed smile"),
        ("230", "웃음_터짐", "허", "laughing brightly holding stomach lightly, joyful radiant eyes"),
    ]

    cover = {}
    for row in cover_specs:
        code, lbl, shot, body = row[:4]
        bg = row[4] if len(row) > 4 else "lounge_night"
        cover[code] = make_pose(lbl, "위장복_공용", f"{shot_tag(shot)}, {body}", "cover", bg)

    field = {}
    for row in field_specs:
        code, lbl, shot, body = row[:4]
        bg = row[4] if len(row) > 4 else "rain_street"
        neg = NO_WEAPON_NEG + ", " + PROP_NEG
        field[code] = make_pose(lbl, "작전복_공용", f"{shot_tag(shot)}, {body}", "field", bg, neg=neg)

    safe = {}
    for row in safe_specs:
        code, lbl, shot, body = row[:4]
        bg = row[4] if len(row) > 4 else "safehouse_room"
        safe[code] = make_pose(lbl, "사복_공용", f"{shot_tag(shot)}, {body}", "safehouse", bg)

    return cover, field, safe


def build_exclusive() -> Dict[str, Any]:
    data = {
        "dom": (401, [
            ("텅빈_금고_앞", "cover", "허", "lounge_night", "open empty iron safe in background, tense narrowed eyes"),
            ("옛사진_내려다봄", "safehouse", "상", "safehouse_room", "(holding small photograph in one hand:1.1), looking down softly, wistful eyes"),
            ("난간에서_홀_내려다봄", "cover", "전", "lounge_night", "standing at wooden balcony railing overlooking dim lounge hall, commanding calm gaze"),
            ("계약서_촛불에_태움", "cover", "허", "lounge_night", "(holding sheet of paper in one hand:1.1), lit candle on table, resolute smirk"),
            ("턱_괴고_응시_마담석", "cover", "무릎 위(좌)", "lounge_night", "seated gracefully at table, chin resting on one hand, poised gaze"),
            ("휴전테이블_맞은편", "field", "허", "red_lantern", "leaning slightly over dark wooden table, intense guarded negotiation gaze"),
            ("문닫힌_홀에_홀로", "safehouse", "전", "lounge_night", "standing alone in quiet closed lounge hall under dim wall lamp, contemplative"),
            ("창가_기대_응시", "cover", "허", "lounge_night", "leaning lightly against window frame, arms loosely folded, cool glamorous look"),
        ]),
        "chl": (411, [
            ("회색신사를_알아봄", "field", "허", "foggy_dock", "frozen in recognition, sharp wide eyes staring into harbor mist, tense"),
            ("손목흉터_소매로_가림", "safehouse", "상", "safehouse_room", "quietly pulling sleeve down over wrist, guarded vulnerable gaze"),
            ("지붕위_감시", "field", "전", "rain_street", "crouched poised on brick rooftop ledge watching misty street below, silent vigil"),
            ("칭찬에_시선피함", "cover", "상", "lounge_night", "blushing faintly looking away sharply, flustered stoic expression"),
            ("구출후_어깨에_기댐_단독", "safehouse", "상", "safehouse_room", "leaning head softly toward frame edge resting quietly, moist eyes, relieved"),
            ("빗속골목_등돌림", "field", "허", "rain_street", "standing turned half away in misty alley glancing back coldly"),
            ("앉아서_손목풀기", "safehouse", "무릎 위(좌)", "safehouse_room", "seated rubbing own wrist lightly, focused quiet gaze"),
            ("무표정_작은미소", "cover", "상", "lounge_night", "tiny rare gentle smile softening cool expression, looking at viewer"),
        ]),
        "evl": (421, [
            ("턱에_손_호기심", "field", "허", "supplier_shop", "one finger resting on chin, head tilted, curious delicate smile"),
            ("쓰러진손님_맥짚기", "cover", "허", "embassy_lounge", "kneeling slightly checking pulse seriously, focused worried gaze"),
            ("납품장부_보고_질림", "field", "허", "supplier_shop", "(holding open notebook:1.1), eyes wide in shocked disbelief, pale blush"),
            ("장갑끼며_미소", "cover", "허", "lounge_night", "adjusting delicate glove smoothly, sweet teasing doll-like smile"),
            ("자책하며_웅크림", "safehouse", "전(좌)", "safehouse_room", "seated hugging knees softly, downcast guilty eyes, drooping shoulders"),
            ("해독성공_안도", "field", "상", "embassy_lounge", "pressing hand lightly to chest, exhaling relieved gentle smile"),
            ("치료_손내밀기", "safehouse", "허", "safehouse_room", "extending one open hand gently toward viewer, caring smile"),
            ("생각에_잠김", "field", "허", "supplier_shop", "head lowered slightly, one hand near chin in thought, serene focus"),
        ]),
        "kzk": (431, [
            ("밀수통로_계단_내려가기", "field", "전", "smuggle_tunnel", "walking down damp brick steps, one hand touching brick wall, alert"),
            ("굴_안_집중", "field", "허", "smuggle_tunnel", "standing still, one hand near chin, intense focused expression"),
            ("가슴앞_주먹쥐기", "safehouse", "상", "safehouse_room", "one closed fist held quietly against chest, somber nostalgic gaze"),
            ("말없이_손내밈", "safehouse", "허", "safehouse_room", "quietly extending one open palm toward viewer, calm gentle eyes"),
            ("사라와_마주쳐_굳음", "field", "허", "rain_street", "stopping abruptly in shock, quiet guarded stare, tense shoulders"),
            ("가슴에_손_안심", "field", "허", "safehouse_room", "one hand resting on own chest, composed reassuring look"),
            ("바에서_돌아보기", "cover", "허", "red_lantern", "standing at bar counter, looking back over shoulder, calm"),
            ("처음_웃음", "safehouse", "상", "safehouse_room", "rare soft genuine smile warming composed face, gentle eye contact"),
        ]),
        "vic": (441, [
            ("지휘실_창가_명령서", "field", "허", "bureau_command", "(holding sheet of paper in one hand:1.1), tall office window, stern gaze"),
            ("배신감_주먹", "field", "허", "bureau_command", "(clenched fist at side:1.1), jaw clenched, turned slightly away, betrayed eyes"),
            ("봉인봉투_망설임", "field", "상", "bureau_command", "(holding white envelope with red wax seal:1.1), conflicted hesitant expression"),
            ("연회장갑_정돈", "cover", "허", "embassy_lounge", "straightening refined glove cuff gracefully, cool dignified composure"),
            ("지휘테이블_짚기", "field", "허", "bureau_command", "both hands resting firmly on empty table, commanding decisive gaze"),
            ("넥타이풀고_소파", "safehouse", "전(좌)", "safehouse_room", "seated relaxed on sofa leaning head back gently, tired relieved smile"),
            ("휴전테이블_맞은편", "field", "허", "red_lantern", "seated upright across negotiation table, unyielding sharp gaze"),
            ("창가_혼자_밤", "safehouse", "허", "safehouse_room", "standing alone beside night window in quiet reflection, soft moonlight"),
        ]),
        "viv": (451, [
            ("외교연회_사교미소", "cover", "허", "embassy_lounge", "poised charming diplomatic smile, looking directly at viewer, confident"),
            ("클러치_쥐고_곁눈질", "cover", "허", "embassy_lounge", "(holding black clutch bag with both hands:1.1), side glance"),
            ("들키고_미소거둠", "field", "상", "embassy_lounge", "smiling mask fading into serious tense stare, guarded eyes"),
            ("숄두르고_진심", "safehouse", "상", "safehouse_room", "wrapped lightly in soft shawl, earnest vulnerable gaze without teasing"),
            ("입가리고_속삭임", "field", "허", "bureau_command", "one hand beside mouth whispering quietly, alert sidelong glance"),
            ("결정적순간_돌아섬", "field", "전", "hotel_blackout", "turning sharply toward viewer in dim candlelight, decisive fearless gaze"),
            ("입술에_손끝", "cover", "상", "lounge_night", "touching lower lip delicately with fingertip, alluring composed gaze"),
            ("무릎담요_잠듦", "safehouse", "전(좌)", "safehouse_room", "asleep peacefully on armchair with soft blanket over lap, calm face"),
        ]),
        "srh": (461, [
            ("머리_매만지기", "cover", "허", "safehouse_room", "fixing hair softly with one hand, playful confident smirk"),
            ("유품봉투_몰래챙김", "field", "허", "evidence_room", "(holding small envelope against chest:1.1), glancing back nervously"),
            ("엄지척_등맡기기", "field", "허", "rain_street", "giving cheerful thumbs up over shoulder, bright reassuring wink"),
            ("머리긁적_비밀고백", "safehouse", "허", "safehouse_room", "scratching cheek shyly with sheepish apologetic smile, blushing"),
            ("고립작전_벽에기대", "field", "허", "warehouse_basement", "back pressed against brick wall catching breath, sharp alert eyes"),
            ("코즈카와_재회_어색", "safehouse", "허", "safehouse_room", "rubbing back of neck awkwardly with conflicted bittersweet smile"),
            ("포니테일_다시묶기", "field", "상", "rain_street", "raising both hands tying ponytail tighter, focused determined look"),
            ("소파에_벌러덩", "safehouse", "전(좌)", "safehouse_room", "lounging relaxed sideways across sofa with cheerful tired grin"),
        ]),
        "cla": (471, [
            ("스탠드앞_들여다봄", "field", "허", "archive", "leaning forward over desk, lit desk lamp, looking down intently"),
            ("해독성공_안경밀기", "field", "상", "archive", "pushing round glasses up bridge of nose with proud bright smile"),
            ("서류더미속_잠듦", "safehouse", "전(좌)", "archive", "asleep at desk, head resting on folded arms, stack of paper, peaceful exhausted face"),
            ("증거목록_대조", "field", "허", "evidence_room", "holding clipboard checking labeled shelf boxes carefully, earnest"),
            ("수줍은_정면", "safehouse", "상", "safehouse_room", "wearing glasses, blushing softly looking straight ahead, shy closed-mouth smile"),
            ("첫위장_어색", "cover", "허", "embassy_lounge", "tugging nervously at fancy attire, shy flustered smile"),
            ("까치발_손뻗기", "field", "전", "archive", "standing on tiptoes, (one arm stretched up high:1.15), looking up, beside tall bookshelf"),
            ("손가락으로_암호세기", "field", "상", "archive", "counting softly on fingers muttering numbers, focused adorable brow"),
        ]),
        "scl": (481, [
            ("카운터_잔들기", "cover", "허", "red_lantern", "(holding glass tumbler in one hand:1.1), behind bar counter, cool smirk"),
            ("쥬크박스_앞", "cover", "전", "red_lantern", "standing with arms loosely folded, glowing vintage jukebox in background, calm gaze"),
            ("빈의자_바라봄", "cover", "허", "red_lantern", "gazing quietly at empty wooden bar stool beside counter, wistful cool"),
            ("정보쪽지_손가락사이", "cover", "상", "red_lantern", "(holding small white paper note:1.1), sly knowing gaze"),
            ("마감후_바의자_맨발", "safehouse", "전(좌)", "red_lantern", "seated lazily on bar stool barefoot after closing, relaxed half smile"),
            ("휴전테이블_중재", "cover", "허", "red_lantern", "palms lightly raised on table mediating calmly, sharp composed eyes"),
            ("문앞_경계", "field", "허", "rain_street", "standing in front of dark wooden bar door at night, vigilant expression"),
            ("빈손바닥_내밀기_장난", "cover", "허", "red_lantern", "extending one open palm toward viewer with dry playful smirk"),
        ]),
        "rvn": (491, [
            ("헤드셋_한쪽귀_감청", "field", "허", "attic_hideout", "pressing one earcup of vintage headphones to ear listening intently"),
            ("무릎안고_웅크림", "field", "전(좌)", "attic_hideout", "huddled seated hugging own knees nervously, trembling wide eyes"),
            ("구출후_울음", "field", "상", "attic_hideout", "tears overflowing with relieved shaky breath, vulnerable face"),
            ("처음받은_사복_어색", "safehouse", "허", "safehouse_room", "holding sweater sleeves shyly looking up blushing, timid gratitude"),
            ("녹음기_앞_긴장", "field", "허", "safehouse_room", "vintage tape recorder on table beside, hands near chest, cautious nervous gaze"),
            ("다락에서_빼꼼", "field", "허", "attic_hideout", "peeking timidly around wooden attic doorway, anxious hopeful eyes"),
            ("작은용기_주먹쥠", "field", "상", "attic_hideout", "clenching small fists near chest gathering courage, determined shy eyes"),
            ("담요둘러쓰고_라디오", "safehouse", "전(좌)", "safehouse_room", "seated wrapped in warm blanket beside vintage radio, relaxed soft smile"),
        ]),
    }
    out = {}
    for ch, (start, rows) in data.items():
        for i, (lbl, outfit, shot, bg, body) in enumerate(rows):
            code = str(start + i)
            neg = NO_WEAPON_NEG + ", " + PROP_NEG
            out[code] = make_pose(lbl, f"전용_{ch}", f"{shot_tag(shot)}, {body}", outfit, bg, neg=neg, characters=[ch])
    return out


def build_special() -> Dict[str, Any]:
    out = {
        "501": make_pose(
            "상복_묵념", "특별_상복",
            f"{shot_tag('허')}, wearing elegant black 1960s mourning dress and black gloves, quiet somber head bow, respectful sorrow",
            "cover", "funeral_chapel", characters=ALL_NO_RVN,
        ),
        "502": make_pose(
            "상복_베일너머_시선", "특별_상복",
            f"{shot_tag('상')}, wearing black 1960s mourning outfit with delicate sheer black hat veil tilted aside, sharp guarded eye contact",
            "cover", "funeral_chapel", characters=ALL_NO_RVN,
        ),
        "503": make_pose(
            "상복_우산아래_전신", "특별_상복",
            f"{shot_tag('전')}, wearing black 1960s mourning coat and heels, holding sleek black umbrella in light rain, melancholic poise",
            "cover", "funeral_chapel", characters=ALL_NO_RVN,
        ),
        "511": make_pose(
            "갈라_입장_전신", "특별_갈라",
            f"{shot_tag('전')}, wearing glamorous 1960s black-tie formal evening gown, poised entrance on grand staircase, alluring calm smile",
            "cover", "hotel_gala",
        ),
        "512": make_pose(
            "손들어_입찰_미소", "특별_갈라",
            f"{shot_tag('허')}, wearing glamorous 1960s black-tie evening gown, one gloved hand raised gracefully to shoulder height, knowing smile",
            "cover", "hotel_gala",
        ),
        "513": make_pose(
            "샹들리에아래_군중속_경계", "특별_갈라",
            f"{shot_tag('허')}, wearing formal evening gown under chandelier light, glancing alertly sideways amidst blurred gala guests",
            "cover", "hotel_gala",
        ),
        "514": make_pose(
            "춤_손내밀기", "특별_갈라",
            f"{shot_tag('허')}, wearing formal evening gown, extending gloved hand gracefully inviting dance toward viewer, warm alluring smile",
            "cover", "hotel_gala",
        ),
        "515": make_pose(
            "정전_촛불_반쪽얼굴", "특별_갈라",
            f"{shot_tag('상')}, wearing formal evening gown, dim flickering candlelight, face half in dramatic shadow, resolute intense eyes",
            "cover", "hotel_blackout",
        ),
        "516": make_pose(
            "결전_결의", "특별_갈라",
            f"{shot_tag('허')}, wearing formal evening gown in dim candlelit ballroom, poised tense stance, unwavering determined gaze",
            "cover", "hotel_blackout",
        ),
    }
    return out


def build_adult_common() -> Dict[str, Any]:
    pair_neg = f"{SPLIT_NEG}, {NOIR_PARTNER_NEG}, {MALE_FACE_NEG}, {NO_WEAPON_NEG}"
    return {
        "301": make_pose("살롱_벽치기_밀착", "성인_공용_스킨십",
            "upper body portrait, (centered composition:1.15), pov, (kabedon, back pressed against velvet-curtained lounge wall:1.15), (single male arm extending from side pressing flat against wall beside shoulder:1.15), looking up slightly, heavy blush, parted lips, flustered alluring gaze",
            "cover", "lounge_night", scene="romance", people="pair", censor="none", mob_tier=1, partner_pos="offscreen", neg=pair_neg),
        "302": make_pose("라운지_백허그_밀착", "성인_공용_스킨십",
            "cowboy shot, side profile view, back hug, hug from behind, cropped male partner, partner head out of frame, male arms wrapped gently around waist, leaning back against chest, heavy blush, shy parted lips, intimate embrace",
            "cover", "lounge_night", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="behind", mob_shadow=True, orientation="landscape", neg=pair_neg),
        "303": make_pose("살롱_밀착_키스", "성인_공용_스킨십",
            "upper body portrait, close-up intimacy, side view, standing close embrace, (passionate mouth-to-mouth kiss, locked lips:1.15), closed eyes in bliss, heavy blush, partner arms around waist, (male partner upper face cropped at frame edge:1.15)",
            "cover", "lounge_night", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="side_kiss", orientation="landscape", neg=pair_neg),
        "304": make_pose("바_카운터_귓속말_유혹", "성인_공용_스킨십",
            "upper body portrait, pov, leaning close near ear whispering softly beside dark wooden bar counter, single male shoulder edge cropped in foreground, heavy blush, sultry teasing half-lidded eyes, parted lips",
            "cover", "red_lantern", scene="romance", people="pair", censor="none", mob_tier=1, partner_pos="offscreen", neg=pair_neg),
        "305": make_pose("골목_작전복_백허그", "성인_공용_스킨십",
            "cowboy shot, side view, back hug under misty brick alley eaves, cropped male partner head out of frame, male arms holding waist tightly in dark trench coat, leaning back smiling softly in relief, light blush",
            "field", "rain_street", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="behind", mob_shadow=True, orientation="landscape", neg=pair_neg),
        "306": make_pose("안전가옥_작전복_키스", "성인_공용_스킨십",
            "upper body portrait, close-up intimacy, side view, relieved passionate kiss right after returning to dim apartment, closed eyes, heavy blush, male partner upper face cropped at edge",
            "field", "safehouse_room", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="side_kiss", orientation="landscape", neg=pair_neg),
        "307": make_pose("은신처_침대_덮치기", "성인_공용_스킨십",
            "cowboy shot, pov from above lying on bed with cream linen, pinned gently beneath viewer, looking up with heavy blush, trembling parted lips, moist eyes, disheveled collar",
            "safehouse", "safehouse_room", scene="romance", people="pair", censor="none", mob_tier=1, partner_pos="offscreen", neg=pair_neg),
        "308": make_pose("은신처_침대_나란히_포옹", "성인_공용_스킨십",
            "cowboy shot, seated closely side by side on bed leaning head gently onto cropped male partner shoulder, partner head out of frame, warm intimate embrace, soft blush, peaceful loving smile",
            "safehouse", "safehouse_room", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="behind", mob_shadow=True, orientation="landscape", neg=pair_neg),
        "309": make_pose("은신처_옷깃_만지작_유혹", "성인_공용_스킨십",
            "upper body portrait, eye level, pulling collar or shoulder strap down playfully with fingertips, exposed collarbone, heavy blush, alluring upturned gaze, inviting soft smile",
            "safehouse", "safehouse_room", scene="romance", people="solo", censor="none", mob_tier=0),
        "310": make_pose("은신처_어깨_키스_애무", "성인_공용_스킨십",
            f"upper body portrait, close-up, {MALE_SHADOW_POS}, partner kissing bare neck and exposed collarbone from side behind, head tilted aside, closed moist eyes, heavy blush, trembling parted lips",
            "safehouse", "safehouse_room", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="behind", neg=pair_neg),
    }


def build_adult_female() -> Dict[str, Any]:
    pair_neg = f"{SPLIT_NEG}, {NOIR_PARTNER_NEG}, {MALE_FACE_NEG}, {NO_WEAPON_NEG}"
    solo_neg = f"{SPLIT_NEG}, {NO_WEAPON_NEG}"
    f = FEMALE_CHARS
    return {
        "311": make_pose("살롱_뒤에서_가슴애무", "성인_여성_착의",
            f"tight bust portrait, chest focus, groping, breast fondling from behind, partner head out of frame, male hands kneading breasts over clothes, heavy blush, moist eyes, (clear visible female eyes:1.15), parted lips",
            "cover", "lounge_night", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="behind", neg=pair_neg, characters=f),
        "312": make_pose("라운지_은밀한_수기봉사", "성인_여성_착의",
            "cowboy shot, pov, seated closely beside sofa, handjob under discreet shadow, looking up with heavy blush, teasing alluring eyes, (clear visible female eyes:1.15), partner head out of frame",
            "cover", "lounge_night", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg, characters=f),
        "313": make_pose("살롱_구강봉사", "성인_여성_착의",
            "upper body portrait, pov from above, kneeling between male thighs, oral, fellatio, looking up with moist eyes, heavy blush, (clear visible female eyes:1.15), partner head out of frame",
            "cover", "lounge_night", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg, characters=f),
        "314": make_pose("살롱_소파_착의후배위", "성인_여성_착의",
            "angled rear view, hips to head, leaning over velvet sofa, skirt lifted, panties pulled aside, vaginal penetration from behind, looking back over shoulder, heavy blush, (clear visible female eyes:1.15), partner head out of frame",
            "cover", "lounge_night", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", orientation="landscape", neg=pair_neg, characters=f),
        "315": make_pose("안전가옥_작전복_착의대면", "성인_여성_착의",
            "cowboy shot, face-to-face seated lap sex against wooden desk, disheveled coat worn open, panties aside, vaginal penetration, legs wrapped around waist, heavy blush, (clear visible female eyes:1.15), partner head out of frame",
            "field", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", neg=pair_neg, characters=f),
        "316": make_pose("사복_반탈의_가슴봉사", "성인_여성_착의",
            "upper body portrait, pov, top pulled down exposing bare breasts, titjob, paizuri, looking up with blushing face, (clear visible female eyes:1.15), parted lips, partner head out of frame",
            "safehouse", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg, characters=f),
        "317": make_pose("사복_구강봉사_사후", "성인_여성_착의",
            "upper body portrait, close-up, kneeling post-oral, heavy blush, misty eyes, (clear visible female eyes:1.15), small saliva strand, panting softly, partner lower body cropped at edge",
            "safehouse", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg, characters=f),
        "318": make_pose("사복_기승위_리드", "성인_여성_착의",
            "cowboy shot, pov lying below, cowgirl position, riding on top with disheveled open shirt, hands resting on viewer chest, flushed smiling face, (clear visible female eyes:1.15), vaginal penetration",
            "safehouse", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="offscreen", neg=pair_neg, characters=f),
        "319": make_pose("사복_착의_후배위_절정", "성인_여성_착의",
            "angled medium shot, rear view, bed edge clothed doggystyle climax, disheveled shirt, gripping bedsheet tightly, heavy blush, ecstatic face, thick cum dripping down thighs, partner head out of frame",
            "safehouse", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", orientation="landscape", neg=pair_neg, characters=f),
        "320": make_pose("살롱_밀회_사후여운", "성인_여성_착의",
            "cowboy shot, after sex, disheveled clothes, sitting exhausted on velvet lounge sofa catching breath, sweat on skin, heavy blush, cum on inner thighs, (clear visible female eyes:1.15)",
            "cover", "lounge_night", scene="adult", people="solo", censor="required", mob_tier=0, neg=solo_neg, characters=f),
        # 321~336 nude full course
        "321": make_pose("욕실_목욕_휴식", "성인_여성_전라",
            "cowboy shot, relaxing nude inside steaming vintage porcelain bathtub, warm bathwater covering lower body, damp hair, gentle languid smile, faint blush",
            "nude", "safehouse_bath", scene="romance", people="solo", censor="none", mob_tier=0, neg=solo_neg, characters=f),
        "322": make_pose("욕실_함께_씻기", "성인_여성_전라",
            "cowboy shot, nude bathing together in steaming clawfoot tub, leaning back against cropped male partner, partner head out of frame, soapy bubbles on skin, heavy blush, (clear visible female eyes:1.15)",
            "nude", "safehouse_bath", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", neg=pair_neg, characters=f),
        "323": make_pose("침실_알몸_키스", "성인_여성_전라",
            "upper body portrait, close-up, nude passionate mouth-to-mouth kiss on bed, closed eyes in bliss, heavy blush, partner arms around bare shoulders, male partner upper face cropped at frame edge",
            "nude", "safehouse_room", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="side_kiss", orientation="landscape", neg=pair_neg, characters=f),
        "324": make_pose("침실_애무_전희", "성인_여성_전라",
            "cowboy shot, supine lying on cream bedsheet, nude foreplay caressing breasts and lower belly, male hands only, heavy blush, trembling parted lips, (clear visible female eyes:1.15)",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="offscreen", neg=pair_neg, characters=f),
        "325": make_pose("침실_구강봉사_시작", "성인_여성_전라",
            "upper body portrait, pov, kneeling nude on bed, oral, fellatio, looking up with heavy blush, moist eyes, (clear visible female eyes:1.15), partner head out of frame",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg, characters=f),
        "326": make_pose("침실_파이즈리_봉사", "성인_여성_전라",
            "upper body portrait, pov, nude kneeling on bed, paizuri, pressing bare breasts together around penis, looking up shyly, heavy blush, (clear visible female eyes:1.15)",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg, characters=f),
        "327": make_pose("침실_정상위_시작", "성인_여성_전라",
            "cowboy shot, (lying flat on back, supine:1.15), pov, nude missionary sex beginning, legs parted gently, vaginal penetration, intense eye contact, heavy blush, (clear visible female eyes:1.15)",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="between_thighs", neg=pair_neg, characters=f),
        "328": make_pose("침실_정상위_절정", "성인_여성_전라",
            "cowboy shot, (lying flat on back, supine:1.15), pov, nude missionary climax, sweat glistening, arms wrapped tightly, ecstatic crying blush face, half-lidded eyes, cum on thighs",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="between_thighs", neg=pair_neg, characters=f),
        "329": make_pose("침실_후배위_시작", "성인_여성_전라",
            "angled rear view, hips to head, nude doggystyle on bedsheets beginning, vaginal penetration from behind, looking back over shoulder, heavy blush, (clear visible female eyes:1.15), partner head out of frame",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", orientation="landscape", neg=pair_neg, characters=f),
        "330": make_pose("침실_후배위_절정", "성인_여성_전라",
            "angled rear view, hips to head, nude doggystyle climax, hands gripping pillows tightly, arched back, intense blush, panting open mouth, thick cum dripping, partner head out of frame",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", orientation="landscape", neg=pair_neg, characters=f),
        "331": make_pose("침실_기승위_리드", "성인_여성_전라",
            "cowboy shot, pov looking up, nude cowgirl position leading confidently, hands on viewer torso, flushed seductive smile, (clear visible female eyes:1.15), vaginal penetration",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="offscreen", neg=pair_neg, characters=f),
        "332": make_pose("침실_기승위_절정", "성인_여성_전라",
            "cowboy shot, pov looking up, nude cowgirl climax, head tilted back arching spine, sweat droplets, intense blush, ecstatic expression, parted mouth moaning",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="offscreen", neg=pair_neg, characters=f),
        "333": make_pose("침실_대면좌위_밀착", "성인_여성_전라",
            f"cowboy shot, side angle, nude lotus seated sex, arms wrapped tightly around partner neck, {MALE_SHADOW_POS}, flushed loving expression, (clear visible female eyes:1.15)",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", neg=pair_neg, characters=f),
        "334": make_pose("침실_측위_밀착본방", "성인_여성_전라",
            f"cowboy shot, lying on side in bed, nude spooning sex, leg raised slightly, {MALE_SHADOW_POS}, breathless intimate blush, moist eyes, (clear visible female eyes:1.15)",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="side_cuddle", orientation="landscape", neg=pair_neg, characters=f),
        "335": make_pose("침실_사후_하반신여운", "성인_여성_전라",
            "from above, after sex, (lying flat on back on bed, supine:1.2), head resting on pillow, arms limp beside head, nude exhausted on rumpled cream bedsheets, glistening sweat, heavy blush, cum on belly and inner thighs, breathing heavily",
            "nude", "safehouse_room", scene="adult", people="solo", censor="required", mob_tier=0, neg=solo_neg + ", " + LYING_NEG, characters=f),
        "336": make_pose("사후_여운_필로우토크", "성인_여성_전라",
            "upper body portrait, lying on side on bed pulling white bedsheet lightly to chest, soft affectionate afterglow smile, warm blush, relaxed loving eyes",
            "nude", "safehouse_room", scene="romance", people="solo", censor="none", mob_tier=0, neg=solo_neg, characters=f),
    }


def build_adult_otokonoko() -> Dict[str, Any]:
    pair_neg = f"{SPLIT_NEG}, {NOIR_PARTNER_NEG}, {MALE_FACE_NEG}, {OTO_SAFE_NEG}, {NO_WEAPON_NEG}"
    solo_neg = f"{SPLIT_NEG}, {OTO_SAFE_NEG}, {NO_WEAPON_NEG}"
    hp_neg = ", (headphones:1.25)"
    o = OTO_CHARS
    return {
        # 351~356 bulge & teasing
        "351": make_pose("오토_밀착하의_미세윤곽", "성인_오토코노코_유혹",
            "cowboy shot, eye level, standing shyly with legs slightly close, form-fitting lower outfit, (subtle small bulge under clothing, slight crotch bulge:1.15), heavy blush, embarrassed upturned gaze, delicate feminine face",
            "cover", "lounge_night", scene="romance", people="solo", censor="none", mob_tier=0, neg=solo_neg, characters=o),
        "352": make_pose("오토_작전복_하이슬릿_유혹", "성인_오토코노코_유혹",
            "cowboy shot, eye level, standing angled three-quarter view, form-fitting outfit, (subtle small bulge under clothing, slight crotch bulge:1.15), shy teasing smirk, faint blush, delicate feminine face",
            "field", "safehouse_room", scene="romance", people="solo", censor="none", mob_tier=0, neg=solo_neg, characters=o),
        "353": make_pose("오토_사복_치마들기_수줍음", "성인_오토코노코_유혹",
            "cowboy shot, lifting hem of oversized shirt or dress slightly with shy fingers, form-fitting underwear outline, (subtle small bulge under clothing:1.15), flustered rosy cheeks, parted lips",
            "safehouse", "safehouse_room", scene="romance", people="solo", censor="none", mob_tier=0, neg=solo_neg, characters=o),
        "354": make_pose("오토_속옷가터_반탈의_유혹", "성인_오토코노코_유혹",
            "cowboy shot, outer clothes removed, wearing delicate lace panties and garter belt with sheer thighhighs, (subtle small bulge under panties:1.15), blushing shy smile, hands nervously near thighs",
            "cover", "safehouse_room", scene="romance", people="solo", censor="none", mob_tier=0, neg=solo_neg + hp_neg, characters=o),
        "355": make_pose("오토_뒤에서_허리밀착", "성인_오토코노코_유혹",
            f"cowboy shot, from behind angled side, {MALE_SHADOW_POS}, partner wrapping arms around narrow waist holding closely, whispering near ear, heavy blush, trembling parted lips, delicate feminine face",
            "cover", "lounge_night", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="behind", neg=pair_neg + hp_neg, characters=o),
        "356": make_pose("오토_사복_침대_반탈의애무", "성인_오토코노코_유혹",
            "cowboy shot, on bedsheets, partially undressed lower clothes pulled aside, male hands caressing slender thighs and waist, heavy blush, shy trembling gaze, delicate feminine face",
            "safehouse", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="offscreen", neg=pair_neg + hp_neg, characters=o),
        # 357~364 foreplay & service
        "357": make_pose("오토_알몸_키스_밀착", "성인_오토코노코_전희",
            "upper body portrait, close-up, nude passionate kiss on bed, closed eyes in shy bliss, heavy blush, slender bare shoulders held softly, male partner upper face cropped at frame edge",
            "nude", "safehouse_room", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="side_kiss", orientation="landscape", neg=pair_neg + hp_neg, characters=o),
        "358": make_pose("오토_쇄골어깨_애무_전희", "성인_오토코노코_전희",
            f"upper body portrait, close-up, nude, {MALE_SHADOW_POS}, partner caressing bare collarbone and slender neck, eyes half-closed, heavy blush, shivering soft moan",
            "nude", "safehouse_room", scene="romance", people="pair", censor="none", mob_tier=2, partner_pos="behind", neg=pair_neg + hp_neg, characters=o),
        "359": make_pose("오토_앞모습_전라_수줍음", "성인_오토코노코_전희",
            "cowboy shot, standing nude shyly trying to cover loosely with trembling hands, slender androgynous feminine body, small soft penis visible slightly, bright red blush, teary embarrassed eyes",
            "nude", "safehouse_room", scene="adult", people="solo", censor="required", mob_tier=0, neg=solo_neg + hp_neg, characters=o),
        "360": make_pose("오토_전립선_애무_움찔", "성인_오토코노코_전희",
            "cowboy shot, nude lying on bed gripping bedsheet tightly, back arched slightly trembling in surprise and pleasure, heavy blush, misty eyes, parted mouth gasping, partner hands only",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="offscreen", neg=pair_neg + hp_neg, characters=o),
        "361": make_pose("오토_은밀한_수기봉사", "성인_오토코노코_전희",
            "cowboy shot, pov, kneeling beside bed in unbuttoned shirt, careful handjob looking up nervously with heavy blush, delicate feminine face, partner head out of frame",
            "safehouse", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg + hp_neg, characters=o),
        "362": make_pose("오토_구강봉사_시작", "성인_오토코노코_전희",
            "upper body portrait, pov from above, kneeling nude, oral, fellatio, looking up with glistening teary eyes, heavy blush, delicate feminine face, partner head out of frame",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg + hp_neg, characters=o),
        "363": make_pose("오토_구강봉사_사후", "성인_오토코노코_전희",
            "upper body portrait, close-up, kneeling nude post-oral, heavy blush, breathless panting, small saliva strand, shy misty eyes, partner lower body cropped at edge",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg + hp_neg, characters=o),
        "364": make_pose("오토_허벅지_밀착봉사", "성인_오토코노코_전희",
            "cowboy shot, pov, nude seated pressing smooth slender thighs closely together in intercrural thighjob, looking up shyly blushing deeply, delicate feminine face",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=3, partner_pos="offscreen", neg=pair_neg + hp_neg, characters=o),
        # 365~373 main intercourse
        "365": make_pose("오토_후배위_시작", "성인_오토코노코_본방",
            "angled rear view, hips to head, nude on all fours on bedsheets, anal penetration from behind beginning, looking back over shoulder nervously, heavy blush, delicate feminine face, partner head out of frame",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", orientation="landscape", neg=pair_neg + hp_neg, characters=o),
        "366": make_pose("오토_후배위_절정", "성인_오토코노코_본방",
            "angled rear view, hips to head, nude doggystyle anal climax, face buried partly in pillow, arched slender back, intense blush, trembling thighs, thick cum dripping, partner head out of frame",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", orientation="landscape", neg=pair_neg + hp_neg, characters=o),
        "367": make_pose("오토_정상위_시작", "성인_오토코노코_본방",
            "cowboy shot, (lying flat on back, supine:1.15), pov, nude missionary anal beginning, slender legs lifted shyly, heavy blush, moist pleading eyes, delicate feminine face",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="between_thighs", neg=pair_neg + hp_neg, characters=o),
        "368": make_pose("오토_정상위_절정", "성인_오토코노코_본방",
            "cowboy shot, (lying flat on back, supine:1.15), pov, nude missionary anal climax, arms hugging viewer tightly, flushed crying ecstatic face, sweat glistening, cum on stomach",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="between_thighs", neg=pair_neg + hp_neg, characters=o),
        "369": make_pose("오토_기승위_리드", "성인_오토코노코_본방",
            "cowboy shot, pov looking up, nude cowgirl riding shyly yet earnestly, hands on viewer chest, flushed sweet smile, delicate feminine face",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="offscreen", neg=pair_neg + hp_neg, characters=o),
        "370": make_pose("오토_기승위_절정", "성인_오토코노코_본방",
            "cowboy shot, pov looking up, nude cowgirl climax, head tilted back arching narrow waist, heavy blush, parted moaning lips, sweat droplets",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="offscreen", neg=pair_neg + hp_neg, characters=o),
        "371": make_pose("오토_대면좌위_밀착", "성인_오토코노코_본방",
            f"cowboy shot, side angle, nude seated face-to-face embrace sex, slender arms clinging tightly around neck, {MALE_SHADOW_POS}, flushed whispering bliss",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="behind", neg=pair_neg + hp_neg, characters=o),
        "372": make_pose("오토_측위_밀착본방", "성인_오토코노코_본방",
            f"cowboy shot, lying on side in bed, nude spooning sex, leg held gently up, {MALE_SHADOW_POS}, breathless rosy blush, moist eyes",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="side_cuddle", orientation="landscape", neg=pair_neg + hp_neg, characters=o),
        "373": make_pose("오토_역정상위_시선교차", "성인_오토코노코_본방",
            "cowboy shot, (lying flat on back, supine:1.15), pov, legs wrapped affectionately around waist, intense shy eye contact, heavy blush, trembling happy smile during climax",
            "nude", "safehouse_room", scene="adult", people="pair", censor="required", mob_tier=2, partner_pos="between_thighs", neg=pair_neg + hp_neg, characters=o),
        # 374~376 afterglow
        "374": make_pose("오토_사후_하반신여운", "성인_오토코노코_사후",
            "from above, after sex, (lying flat on back on bed, supine:1.2), head resting on pillow, arms limp beside head, nude exhausted on rumpled bedsheet, glistening sweat, heavy blush, cum on belly and slender thighs, languid satisfied eyes",
            "nude", "safehouse_room", scene="adult", people="solo", censor="required", mob_tier=0, neg=solo_neg + hp_neg + ", " + LYING_NEG, characters=o),
        "375": make_pose("오토_가터벨트_사후여운", "성인_오토코노코_사후",
            "cowboy shot, after sex, wearing only disheveled open shirt and garter straps with thighhighs, (subtle small bulge outline:1.1), exhausted blush, soft dazed smile",
            "safehouse", "safehouse_room", scene="romance", people="solo", censor="none", mob_tier=0, neg=solo_neg + hp_neg, characters=o),
        "376": make_pose("오토_필로우토크_미소", "성인_오토코노코_사후",
            "upper body portrait, lying on side pulling cream bedsheet softly to collarbone, shy affectionate afterglow smile, warm blush, tender gaze",
            "nude", "safehouse_room", scene="romance", people="solo", censor="none", mob_tier=0, neg=solo_neg + hp_neg, characters=o),
    }


def write_json(name: str, obj: Dict[str, Any]) -> None:
    (OUT_DIR / name).write_text(json.dumps(obj, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> None:
    meta = build_meta()
    cover, field, safe = build_common_90()
    excl = build_exclusive()
    spec = build_special()
    ad_com = build_adult_common()
    ad_fem = build_adult_female()
    ad_oto = build_adult_otokonoko()

    write_json("meta_and_backgrounds.json", meta)
    write_json("01_cover.json", cover)
    write_json("02_field.json", field)
    write_json("03_safehouse.json", safe)
    write_json("04_exclusive.json", excl)
    write_json("05_special.json", spec)
    write_json("06_adult_common.json", ad_com)
    write_json("07_adult_female.json", ad_fem)
    write_json("08_adult_otokonoko.json", ad_oto)

    all_poses: Dict[str, Any] = {}
    for name, part in [
        ("01_cover.json", cover),
        ("02_field.json", field),
        ("03_safehouse.json", safe),
        ("04_exclusive.json", excl),
        ("05_special.json", spec),
        ("06_adult_common.json", ad_com),
        ("07_adult_female.json", ad_fem),
        ("08_adult_otokonoko.json", ad_oto),
    ]:
        overlap = set(all_poses) & set(part)
        if overlap:
            raise ValueError(f"Duplicate codes in {name}: {sorted(overlap)}")
        all_poses.update(part)

    ordered = {k: all_poses[k] for k in sorted(all_poses, key=lambda s: int(s))}
    out_pack = ROOT_DIR / "data" / "pose_packs" / "spy_noir" / "v1.json"
    out_pack.write_text(json.dumps({**meta, "poses": ordered}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"BUILD_OK: {out_pack} ({len(ordered)} poses, {len(meta['backgrounds'])} backgrounds)")


if __name__ == "__main__":
    main()
