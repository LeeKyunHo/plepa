---
name: plepa-claude-bridge
description: >-
  Use this skill when the same bug survives two fix attempts, before designing
  an experiment of 32+ images or 1+ hour, or when auditing censor, security,
  delete, or concurrency code, to consult Claude Code through the read-only
  bridge scripts/ask_claude.py.
---

# PLEPA Claude Bridge (읽기 전용 자문 호출 전담)

Claude는 코드를 읽고 답만 합니다. 파일 수정·테스트·Git은 Antigravity가 맡습니다.

## 1. 호출 조건
| 부른다 | 부르지 않는다 |
| :--- | :--- |
| 같은 버그를 2번 고쳐도 실패 | 로그에 원인이 드러난 버그 |
| 32장 이상 또는 1시간 이상 실험의 설계(실행 전 1회) | 단순 편집·포맷·문서·배치 실행 |
| 검열·보안·삭제·동시성 코드의 구현 후 감사 | 이미지 육안 판정, 캐릭터·포즈 콘텐츠 작성 |
| 서드파티 노드 내부 동작 분석 | 테스트로 바로 확인할 수 있는 질문 |

- `GEMINI.md` 10.2의 1회 수정 후 중단 규칙이 우선합니다. 사용자가 재시도를 승인했고 그 2번째 수정도 실패했을 때 호출합니다.

## 2. 고정 실행 절차
1. `handoff/poc_requests/`의 예시 형식으로 요청 JSON을 `handoff/requests/<id>.json`에 작성합니다. 형식은 `scripts/claude_bridge/request.schema.json`을 따릅니다.
   - 질문은 하나, 파일은 8개 이하, 전체 6,000자 이하입니다.
   - `facts`에는 해석이 아닌 원수치(`4/32`)와 출처를, 확인하지 않은 추정은 `hypotheses`에 적습니다.
   - 연령 등급·검열처럼 판단에 영향을 주는 콘텐츠 성격은 숨기지 말고 `content_note`에 한 줄로 적습니다.
2. 실행합니다. 이미 쓴 `id`는 거부되므로 매번 새 `id`를 씁니다.
   ```powershell
   .\.venv\Scripts\python.exe scripts/ask_claude.py handoff/requests/<id>.json
   ```
3. `handoff/<id>/response.json`을 읽습니다. `code_verified`는 **근거 위치가 실제로 있다는 뜻일 뿐**이므로 해당 줄을 직접 열어 주장을 확인합니다. `inferred`는 `how_to_check`로 검증하기 전에는 사실로 보고하지 않습니다.
4. 요청받은 범위 안에서만 반영하고 테스트합니다. 구조·임계치·시그니처 변경은 사용자 승인을 먼저 받습니다.

## 3. 절대 금지
- 한 문제에 자동 호출은 **최대 2회**입니다(2회째는 `need_info` 답변 또는 직전 답의 검증용). 그 뒤에는 멈추고 사용자에게 보고합니다. 이 횟수는 스크립트가 막지 않으므로 직접 지킵니다.
- Claude의 답변만을 근거로 다음 호출·대량 생성·다운로드·삭제·커밋·푸시를 하지 않습니다.
- `data/`·`projects/`·에셋·토큰 파일의 내용을 `question`이나 `facts`에 붙여 넣어 차단을 우회하지 않습니다.
- `--bare` 사용, 차단 목록 완화, 일일 한도(10회·추정 $3) 상향은 사용자 승인 없이 하지 않습니다.
- `ANTHROPIC_API_KEY`/`ANTHROPIC_AUTH_TOKEN` 감지로 중단되면 키 값을 출력하지 말고 변수 이름만 사용자에게 알립니다.

## 4. 종료 보고
호출 `id`, 횟수, 채택한 제안과 버린 제안(이유), 직접 검증한 결과, 강등된 근거 수(`demoted_evidence_count`)를 보고합니다.

## 5. 래퍼를 수정했을 때의 검증 커맨드 (Gate)
```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_ask_claude.py -q
```
