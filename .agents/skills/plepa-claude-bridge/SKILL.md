---
name: plepa-claude-bridge
description: >-
  Use this skill proactively before technical architecture/design, new pipeline
  or training parameter decisions, experiments of 32+ images or 1+ hour,
  multi-file code construction, or security/concurrency work, to consult
  Claude via scripts/ask_claude.py or delegate isolated patch drafts via
  scripts/delegate_claude.py.
---

# PLEPA Claude Bridge (선제 설계 자문 & 격리 구현 위임)

- **Claude Code (기술 수석)**: 설계·파라미터 결정·원인 진단·코드 감사(`ask_claude.py`) 및 격리 폴더에서 `patch.diff` 초안 구축(`delegate_claude.py`). **메인 워킹트리는 절대 직접 수정하지 않습니다.**
- **Antigravity (디렉터·오퍼레이터)**: 기술 명세를 먼저 정리해 Claude에게 선제 의뢰 → `patch.diff` 전수 검수 및 메인 Gate 테스트 → GPU 배치·육안 검수 → 실측 데이터를 다시 Claude에 넘겨 검증합니다.

## 1. 두 레일과 선제 호출 조건
| 레일 | 도구 | 언제 **먼저** 부르는가 | 부르지 않는다 |
| :--- | :--- | :--- | :--- |
| **자문 (`ask`)** | `scripts/ask_claude.py` | 새 파이프라인·학습 파라미터·아키텍처 설계(착수 전), 32장+/1h+ 실험 설계, 보안·동시성 감사, 실측 결과 해석, 서드파티 노드 분석 | 단순 편집·문서·배치 실행, 이미지 육안 판정 |
| **구축 위임 (`delegate`)** | `scripts/delegate_claude.py` | 신규 모듈(80줄+)·2파일+ 설계+구현 초안, 보안·동시성 코드 초안, Antigravity가 1회 수정에 실패한 구현(Single-Retry Rule 준수) | 차단 경로(`data/`, `projects/` 등), 콘텐츠/프롬프트 작성, 단순 1줄 오타 |

## 2. 고정 실행 절차

### A. 자문 (`ask_claude.py`)
1. `handoff/requests/<id>.json` 작성 (`scripts/claude_bridge/request.schema.json` 준수, 6,000자/8파일 이하, `facts`엔 원수치+출처, 추정은 `hypotheses`, 콘텐츠 성격은 `content_note` 한 줄).
2. 실행: `..\plepa\.venv\Scripts\python.exe scripts/ask_claude.py handoff/requests/<id>.json`
3. `handoff/<id>/response.json`의 `code_verified` 위치를 직접 열어 확인하고, `inferred`는 검증 전 사실로 보고하지 않습니다.

### B. 격리 구축 위임 (`delegate_claude.py`)
1. `handoff/requests/<id>.json` 작성 (`id`, `goal`, `files`<=12, `write_files`>=1, `test_files`, `constraints`, `content_note`; 8,000자 이하).
2. 실행 (기본 `--run-tests` 꺼짐 — Claude 작성 코드를 OS 샌드박스 없이 자동 실행하지 않음):
   ```powershell
   ..\plepa\.venv\Scripts\python.exe scripts/delegate_claude.py handoff/requests/<id>.json
   ```
3. `handoff/<id>/patch.diff`를 전부 읽고 검수한 뒤 메인에서 `git apply --check handoff/<id>/patch.diff` 확인 → 사용자 승인(또는 요청 범위 내 적용) 후 메인 Gate `pytest`를 실행합니다.
4. `delegate` 후에도 실패하면 재시도 루프 없이 즉시 중단·보고합니다.

## 3. 절대 금지 (공통 가드)
- 한 문제에 `ask`+`delegate` 합산 자동 호출은 **최대 4회**입니다. 초과 시 멈추고 사용자에게 보고합니다.
- 두 레일은 `handoff/.bridge.lock`으로 일일 기본 한도(`20회`·추정 `$6.00`)를 원자적으로 공유합니다.
- **비루프 승인 연장**: 동일한 실패를 반복하는 회귀·무한 루프 상태에서는 즉시 중단합니다. 반면 정상적인 후속 설계·단계 확장이라면 **사용자 허락 하에** `--max-daily-calls` / `--max-daily-usd` 또는 문제당 횟수를 추가 상향할 수 있습니다(무단 상향 금지).
- Claude의 답변/patch만으로 연쇄 위임, 대량 생성, 다운로드, 삭제, 커밋, 푸시를 하지 않습니다.
- `data/`, `projects/`, `assets/`, `legacy/`, `*_origin/`, `docs/platforms/젠잇/작품/`, `docs/platforms/베이비챗/작품/`, `docs/platforms/노벨챗/작품/`, `docs/platforms/지난버전/`, `POSE_MAPPING.md` 내용을 요청 본문에 붙여 넣어 차단을 우회하지 않습니다.
- `--bare` 사용, 차단 목록 완화, 과금 환경변수(`ANTHROPIC_API_KEY`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_BASE_URL`, `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`) 우회는 금지합니다.

## 4. 종료 보고
호출 `id`·레일(`ask`/`delegate`)·횟수, `patch.diff` 검수/적용 여부, 채택·보류 이유, 메인 Gate 테스트 결과, 강등 근거 수(`demoted_evidence_count`)를 보고합니다.

## 5. 브리지 수정 시 검증 커맨드 (Gate)
```powershell
..\plepa\.venv\Scripts\python.exe -m pytest tests/test_ask_claude.py tests/test_delegate_claude.py tests/test_contract_guards.py -q
```
