"""
scripts/validate_genit_tabs8.py
제작법 v3.2의 8개 탭 완성본(작품 설명·등록 정보·시작 설정·프롬프트·캐릭터·설정집·이미지·에셋) 전용 검증 규칙.
캐릭터·설정집·변수·에셋 규칙은 5탭과 같아 validate_genit_rules를 그대로 쓰고, 달라진 프롬프트·시작 설정·작품 설명만 다룬다.
"""

from __future__ import annotations

import re
from typing import Dict, List

from scripts.validate_genit_rules import GENIT_HIDDEN_LIMIT, GENIT_PROMPT_COMBINED_LIMIT

TAB8_WORK_TITLE_LIMIT = 50
TAB8_TAGLINE_LIMIT = 20
TAB8_TAG_COUNT_LIMIT = 10
TAB8_ROUTE_COUNT_LIMIT = 20
TAB8_ROUTE_TITLE_LIMIT = 20
TAB8_PROLOGUE_LIMIT = 3000
TAB8_REPLY_COUNT_LIMIT = 3
TAB8_REPLY_LIMIT = 1000

_FENCE_RE = re.compile(r"^```[a-z]*\n(.*?)^```", re.DOTALL | re.MULTILINE)
_TAB_RE = re.compile(r"^# [^\n]*\[탭 ([①-⑧])[^\n]*$", re.MULTILINE)
_ROUTE_RE = re.compile(r"^## 시작 설정 \d+\.\s*(.+)$", re.MULTILINE)
_FIELD_RE = re.compile(r"^\* \*\*([^\n*]+?)\s*(?:\([^\n]*)?\*\*:", re.MULTILINE)
_ROUTE_FIELDS = ("제목", "프롤로그", "히든 프롬프트", "추가 프롬프트", "추천 답변")


def is_tab8_document(body: str) -> bool:
    """탭 번호를 ①~⑧로 쓰는 8개 탭 완성본인지 판별합니다."""
    return bool(_TAB_RE.search(body))


def split_tabs(body: str) -> Dict[str, str]:
    """본문을 탭 번호(①~⑧)별 구간으로 나눕니다."""
    heads = list(_TAB_RE.finditer(body))
    ends = [h.start() for h in heads[1:]] + [len(body)]
    return {h.group(1): body[h.end():end] for h, end in zip(heads, ends)}


def _blocks(text: str) -> List[str]:
    return [b.strip() for b in _FENCE_RE.findall(text)]


def _split_by(pattern: re.Pattern, text: str) -> Dict[str, str]:
    """제목 패턴 뒤부터 다음 제목 전까지를 이름별로 모읍니다."""
    heads = list(pattern.finditer(text))
    ends = [h.start() for h in heads[1:]] + [len(text)]
    return {h.group(1).strip(): text[h.end():end] for h, end in zip(heads, ends)}


def _check_len(label: str, text: str, limit: int, errors: List[str]) -> None:
    if len(text) > limit:
        errors.append(f"{label} {limit:,}자 초과: {len(text):,}자")


def validate_description_tab(tab: str, errors: List[str]) -> None:
    """[탭 ①] 제목·한 줄 소개·태그 한도를 검증합니다."""
    sections = _split_by(re.compile(r"^### \d+\. ([^\n(]+)[^\n]*$", re.MULTILINE), tab)
    for name, limit in (("제목", TAB8_WORK_TITLE_LIMIT), ("한 줄 소개", TAB8_TAGLINE_LIMIT)):
        blocks = _blocks(sections.get(name, ""))
        if not blocks:
            errors.append(f"[탭 ①] '{name}' 칸을 찾을 수 없습니다.")
            continue
        _check_len(f"[탭 ①] {name}", blocks[0], limit, errors)
    tag_blocks = _blocks(sections.get("태그", ""))
    tags = [t for t in (tag_blocks[0] if tag_blocks else "").split(",") if t.strip()]
    if len(tags) > TAB8_TAG_COUNT_LIMIT:
        errors.append(f"[탭 ①] 태그 {TAB8_TAG_COUNT_LIMIT}개 초과: {len(tags)}개")


def _validate_route(name: str, text: str, errors: List[str]) -> str:
    """시작 설정 1개의 칸을 검증하고 추가 프롬프트를 반환합니다."""
    raw = _split_by(_FIELD_RE, text)
    fields = {key: _blocks(raw.get(key, "")) for key in _ROUTE_FIELDS}
    missing = [key for key, blocks in fields.items() if not blocks]
    if missing:
        errors.append(f"{name}: 칸 누락 ({', '.join(missing)})")

    def first(key: str) -> str:
        return fields[key][0] if fields[key] else ""

    _check_len(f"{name} 제목", first("제목"), TAB8_ROUTE_TITLE_LIMIT, errors)
    _check_len(f"{name} 프롤로그", first("프롤로그"), TAB8_PROLOGUE_LIMIT, errors)
    _check_len(f"{name} 히든 프롬프트", first("히든 프롬프트"), GENIT_HIDDEN_LIMIT, errors)
    if fields["프롤로그"] and "[@id=Status|" not in first("프롤로그"):
        errors.append(f"{name} 프롤로그 말미에 [@id=Status|...] 호출문 누락")
    replies = fields["추천 답변"]
    if len(replies) > TAB8_REPLY_COUNT_LIMIT:
        errors.append(f"{name} 추천 답변 {TAB8_REPLY_COUNT_LIMIT}개 초과: {len(replies)}개")
    for reply in replies:
        _check_len(f"{name} 추천 답변", reply, TAB8_REPLY_LIMIT, errors)
    return first("추가 프롬프트")


def validate_tab8_prompts(body: str, errors: List[str]) -> None:
    """[탭 ①·③·④] 작품 설명, 시작 설정, 프롬프트 + 최장 추가 프롬프트(<=12,000자)를 검증합니다."""
    tabs = split_tabs(body)
    absent = [num for num in "①②③④⑤⑥⑦⑧" if num not in tabs]
    if absent:
        errors.append(f"8개 탭 중 누락: {' '.join(absent)}")
    validate_description_tab(tabs.get("①", ""), errors)

    main_blocks = _blocks(tabs.get("④", ""))
    if not main_blocks:
        errors.append("[탭 ④] 프롬프트 본문을 찾을 수 없습니다.")
    main_len = len(main_blocks[0]) if main_blocks else 0

    routes = _split_by(_ROUTE_RE, tabs.get("③", ""))
    if not routes:
        errors.append("[탭 ③] 시작 설정(## 시작 설정 1. ...)을 찾을 수 없습니다.")
    if len(routes) > TAB8_ROUTE_COUNT_LIMIT:
        errors.append(f"[탭 ③] 시작 설정 {TAB8_ROUTE_COUNT_LIMIT}개 초과: {len(routes)}개")
    longest = max((len(_validate_route(name, text, errors)) for name, text in routes.items()), default=0)

    total = main_len + longest
    if total > GENIT_PROMPT_COMBINED_LIMIT:
        errors.append(f"프롬프트 + 최장 추가 프롬프트 {GENIT_PROMPT_COMBINED_LIMIT:,}자 초과: {total:,}자")
    print(f"\n📊 [1] 8개 탭 · 시작 설정 {len(routes)}개 · 프롬프트 {main_len:,} + 최장 추가 {longest:,} = {total:,} / {GENIT_PROMPT_COMBINED_LIMIT:,}자")
