"""
tests.test_genit_work_integrity
Gen-IT 완성본(docs/platforms/젠잇/작품/*.md, 5탭·8탭)의 글자 수 한도·통일 변수·이미지 참조 검사와 검사기 자체의 테스트.
"""

import warnings

import pytest

from scripts.validate_genit_rules import (
    GENIT_HIDDEN_LIMIT,
    GENIT_PROMPT_COMBINED_LIMIT,
    is_finished_work,
    validate_prompts_section,
    validate_vars_and_assets,
)
from scripts.validate_genit_tabs8 import validate_tab8_prompts
from scripts.validate_genit_work import list_finished_works, validate_document


def _build_prompt_section_body(
    main_len: int,
    add_len: int,
    hidden_len: int = 500,
    prologue_len: int = 200,
) -> str:
    """Gen-IT 5탭 프롬프트 길이 검증용 최소 마크다운 본문을 생성합니다."""
    main_text = "A" * main_len
    status_call = "[@id=Status|turn=1|time=낮|location=도서관]"
    prol_text = status_call + ("B" * max(0, prologue_len - len(status_call)))
    hidden_text = "C" * hidden_len
    add_text = "D" * add_len
    return (
        "## 2-0. [메인 프롬프트]\n```text\n"
        f"{main_text}\n```\n\n"
        "## 2-1. [시작 설정 1: 테스트 루트]\n"
        "```text\n테스트 루트\n```\n"
        f"```text\n{prol_text}\n```\n"
        f"```text\n{hidden_text}\n```\n"
        f"```text\n{add_text}\n```\n"
        "```text\n추천 답변\n```\n"
    )


def _build_tab8_body(**change: str) -> str:
    """8개 탭 형식의 최소 완성본. change로 칸 하나를 바꿔 검사기가 잡는지 확인합니다."""
    v = {"title": "제목", "tagline": "소개", "tags": "가, 나", "route": "루트", "prologue": "시작 [@id=Status|day=1]",
         "hidden": "초반", "add": "규칙", "replies": "```text\n답변\n```", "main": "본문", "tab3": "# 🎬 [탭 ③ 시작 설정]", **change}
    return (
        f"# 🗂️ [탭 ① 작품 설명]\n### 1. 제목 (50자 이내)\n```text\n{v['title']}\n```\n"
        f"### 3. 한 줄 소개 (20자 이내)\n```text\n{v['tagline']}\n```\n### 4. 태그 (최대 10개)\n```text\n{v['tags']}\n```\n"
        f"# 🏷️ [탭 ② 등록 정보]\n{v['tab3']}\n## 시작 설정 1. 루트\n"
        f"* **제목 (20자 이내)**:\n```text\n{v['route']}\n```\n"
        f"* **프롤로그 (3,000자 이내 — `[@id=Status|...]`로 끝냄)**:\n```markdown\n{v['prologue']}\n```\n"
        f"* **히든 프롬프트 (2,000자 이내)**:\n```text\n{v['hidden']}\n```\n"
        f"* **추가 프롬프트 (해당 설정 매 턴)**:\n```text\n{v['add']}\n```\n* **추천 답변 (최대 3개)**:\n{v['replies']}\n"
        f"# 🧠 [탭 ④ 프롬프트]\n```markdown\n{v['main']}\n```\n"
        "# 👥 [탭 ⑤ 캐릭터]\n# 📚 [탭 ⑥ 설정집]\n# 🖼️ [탭 ⑦ 이미지]\n# 🧩 [탭 ⑧ 에셋]\n"
    )


@pytest.mark.works
@pytest.mark.parametrize("path", list_finished_works(), ids=lambda p: p.stem)
def test_finished_work_documents(path):
    """docs/platforms/젠잇/작품/의 완성본마다 글자 수·칸·변수 규칙을 검사합니다. 아직 없는 이미지는 실패가 아니라 경고로 알립니다."""
    missing = []
    _, errors, _ = validate_document(path, use_cache=False, missing_assets=missing)
    if missing:
        warnings.warn(f"{path.name}: 아직 없는 이미지 {len(missing)}건 (예: {missing[0]})", stacklevel=1)
    assert not errors, "\n".join(errors)


@pytest.mark.parametrize("meta, body, expected", [
    ({"roster": "a", "status": "active"}, "# 👥 [탭 4: 캐릭터]", True),
    ({"roster": "a"}, "# 🧠 [탭 ④ 프롬프트]", True),
    ({"roster": "a", "status": "active"}, "탭 제목이 깨진 완성본", True),
    ({"roster": "a", "status": "설계안"}, "# 설계서", False),
    ({"status": "active"}, "# 제작법", False),
    ({}, "# 검토 보고서", False),
    ({"status": "template", "roster": "a"}, "# 👥 [탭 4: 캐릭터]", False),
])
def test_only_finished_works_are_selected(meta, body, expected):
    """설계서·보고서·제작법은 빼고, 완성본은 표시가 조금 깨져도 놓치지 않습니다."""
    assert is_finished_work(meta, body) is expected


def test_tab8_minimal_document_passes():
    errors = []
    validate_tab8_prompts(_build_tab8_body(), errors)
    assert errors == []


@pytest.mark.parametrize("change, message", [
    ({"title": "가" * 51}, "제목 50자 초과"),
    ({"tagline": "가" * 21}, "한 줄 소개 20자 초과"),
    ({"tags": ",".join("가나다라마바사아자차카")}, "태그 10개 초과"),
    ({"route": "가" * 21}, "제목 20자 초과"),
    ({"prologue": "[@id=Status|x]" + "가" * 3000}, "프롤로그 3,000자 초과"),
    ({"prologue": "상태창 없음"}, "호출문 누락"),
    ({"hidden": "가" * 2001}, "히든 프롬프트 2,000자 초과"),
    ({"main": "가" * 11000, "add": "나" * 1001}, "12,000자 초과"),
    ({"replies": "```text\n답\n```\n" * 4}, "추천 답변 3개 초과"),
    ({"replies": "```text\n" + "가" * 1001 + "\n```"}, "추천 답변 1,000자 초과"),
    ({"replies": ""}, "칸 누락"),
    ({"tab3": "# 시작 설정"}, "탭 중 누락"),
])
def test_tab8_rule_violations_are_caught(change, message):
    """8개 탭 완성본의 한도 위반을 하나씩 잡아내는지 확인합니다."""
    errors = []
    validate_tab8_prompts(_build_tab8_body(**change), errors)
    assert any(message in e for e in errors), errors


def test_missing_images_are_errors_unless_collected():
    """CLI 검사는 없는 이미지를 오류로, 작품 점검은 '아직 안 만듦'으로 셉니다."""
    body = "```text\nabc_001_미소.webp {{url}}abc/abc_001_미소.webp\n```"
    errors, missing = [], []
    validate_vars_and_assets(body, {"002_감탄"}, errors)
    assert len(errors) == 1
    validate_vars_and_assets(body, {"002_감탄"}, [], missing)
    assert len(missing) == 1


def test_genit_prompt_combined_limit_12000_boundary():
    """메인 + max(추가) == 12,000자(9,500+2,500)는 통과하고, 12,001자(9,501+2,500)는 실패해야 합니다."""
    assert GENIT_PROMPT_COMBINED_LIMIT == 12000

    ok_errors = []
    validate_prompts_section(_build_prompt_section_body(9500, 2500), ok_errors)
    assert ok_errors == []

    fail_errors = []
    validate_prompts_section(_build_prompt_section_body(9501, 2500), fail_errors)
    assert len(fail_errors) == 1
    assert "12,000자 초과" in fail_errors[0]


def test_genit_hidden_prompt_is_independent_buffer():
    """히든 프롬프트(<=2,000자)는 12,000자 합산 한도에 포함되지 않는 독립 버퍼로 동작해야 합니다."""
    assert GENIT_HIDDEN_LIMIT == 2000

    ok_errors = []
    validate_prompts_section(_build_prompt_section_body(9500, 2500, hidden_len=2000), ok_errors)
    assert ok_errors == []

    hidden_fail_errors = []
    validate_prompts_section(_build_prompt_section_body(9500, 2500, hidden_len=2001), hidden_fail_errors)
    assert len(hidden_fail_errors) == 1
    assert "히든 프롬프트 2,000자 초과" in hidden_fail_errors[0]
