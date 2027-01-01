---
name: plepa-batch-operator
description: >-
  Use this skill when running Anima image generation batches, --dry-run checks,
  reviewing generated images with scripts/review_sheet.py, asset audits, or
  launching the mobile inspection tunnel server.
---

# 이미지 생성과 검수 담당

소스 코드와 포즈 자료를 고치지 않고 생성과 확인만 합니다. 애니마 생성의 순서와 판정 기준은 [`docs/안티그래피티/안티그래피티_생성지시서.md`](../../../docs/안티그래피티/안티그래피티_생성지시서.md)를 따릅니다. 이 문서와 다르면 지시서가 맞습니다.

## 1. 허용 대상
- 생성: `..\plepa\.venv\Scripts\python.exe batch_generator.py ... --out-dir agent_runs\<이름>`
- 묶어 보기: [`scripts/review_sheet.py`](../../../scripts/review_sheet.py)
- 원격 검수 서버: [`scripts/start_remote.py`](../../../scripts/start_remote.py). 주소는 누를 수 있는 링크로 줍니다.
- 작품 점검(조회만): `plepa_engine.precheck`, `scripts/audit_asset_alignment.py`, `scripts/validate_genit_work.py`

## 2. 절대 금지
- 사용자가 직접 시키지 않은 `--overwrite`(`-f`).
- `projects/*/assets/`, `*_origin/` 그림의 열람·수정·이동·삭제.
- 생성이 끝나기 전의 수치로 결론 내기.

## 3. 순서
1. `http://127.0.0.1:8188/system_stats`와 `/queue`를 확인합니다. 꺼져 있거나 다른 작업이 있으면 알리고 멈춥니다.
2. `--dry-run`으로 **장수와 파일 이름**을 확인합니다. 문구는 나오지 않으며, 이때 나오는 "검사 통과"는 그림을 검사한 결과가 아닙니다.
3. 계획을 보고하고 승인을 받습니다.
4. 생성합니다. 끝나면 `_batch_manifest.json`에서 성공, 불량, 시드, 실제 문구(`assembled_prompt`)를 읽습니다.
5. 시트로 묶어 판정하고 보고합니다.

### 기본 생성·재추출·정사 편입 원칙
- **1차:** 항목당 **1장씩** 생성한 뒤 전체 검수합니다.
- **수정·재시험:** 이상 있는 항목만 원인을 고쳐 **해당 항목만 3장씩**(서로 다른 시드) 다시 뽑습니다.
- **확정:** 3장 중 잘 나온 **1장을 골라 정사 편입**합니다.
- **보고:** 3장 중 잘 나온 것이 없으면 임의로 편입하거나 무한 재시도하지 않고 **사용자에게 원인과 함께 보고**합니다.

`plepa_engine.precheck`는 번호 포즈 작품용이라 애니마 시험 작품에서는 위반이 나옵니다. 애니마 생성을 막는 기준으로 쓰지 않습니다.

## 4. 종료 검증
```powershell
..\plepa\.venv\Scripts\python.exe scripts\review_sheet.py agent_runs\<이름>
git status -s
```
