---
name: plepa-doc-notebook-sync
description: >-
  Use this skill when updating documentation, writing development journal entries,
  refreshing Gemini notebook snapshots via scripts/export_context.py, or preparing
  clean Git commits and pushes.
---

# PLEPA Doc & Gemini Notebook Sync (서류 · 개발일지 · 노트북 스냅샷 전담)

이 스킬이 활성화되면 서류 정합성 동기화, 외부 Gemini 노트북 스냅샷 갱신, 무결성 검증 및 분할 커밋 절차를 수행합니다.

## 1. 허용 파일 (Whitelist)
- Active SSOT 서류: [`GEMINI.md`](../../../GEMINI.md), [`POSE_MAPPING.md`](../../../POSE_MAPPING.md), [`사용법.txt`](../../../사용법.txt), [`README.md`](../../../README.md), [`docs/DOCUMENTATION_GUIDE.md`](../../../docs/DOCUMENTATION_GUIDE.md), [`docs/AI_HANDOVER_GUIDE.md`](../../../docs/AI_HANDOVER_GUIDE.md), [`docs/운영/RUNBOOK.md`](../../../docs/운영/RUNBOOK.md), [`docs/운영/GUI_GUIDE.md`](../../../docs/운영/GUI_GUIDE.md), [`docs/플에파_기능명세.md`](../../../docs/플에파_기능명세.md), [`docs/운영/번호_포즈_규칙.md`](../../../docs/운영/번호_포즈_규칙.md), [`docs/운영/두_폴더_나눔_안내.md`](../../../docs/운영/두_폴더_나눔_안내.md), [`docs/개발일지.md`](../../../docs/개발일지.md)
- 스냅샷·드리프트·훅 도구: [`scripts/export_context.py`](../../../scripts/export_context.py), `scripts/context_exporter/*.py`, [`scripts/check_doc_sync.py`](../../../scripts/check_doc_sync.py), [`scripts/doc_sync_rules.py`](../../../scripts/doc_sync_rules.py), [`scripts/install_git_hooks.py`](../../../scripts/install_git_hooks.py), `context_snapshot/*` (`.gitignore` 대상)
- 운영 스크립트 인덱스: [`scripts/README.md`](../../../scripts/README.md)

## 2. 절대 금지 (Blacklist)
- 지운 SDXL·검열·FLUX 자료를 되살리지 않습니다. 지난 내용은 `git show main:경로`로 봅니다.
- 그림에서 알게 된 것은 `docs/애니마/`에 적습니다. `docs/개발일지.md`에는 코드와 폴더의 큰 변경만 적습니다(`GEMINI.md` 5조).
- Git 커밋 메시지에 성인물·신체 부위·성적 행동 등 민감 어휘 포함 금지 (`GEMINI.md` 2조).
- `check_doc_sync.py`, `pytest`에 **새로 생긴 실패**가 있으면 `git push` 금지. 원래 있던 실패는 [`docs/ANIMA_BRANCH.md`](../../../docs/ANIMA_BRANCH.md) 7절에 있습니다.
- `main`에 푸시, 이력 변경(rebase, reset, amend, 강제 푸시) 금지.
- `output/`, `projects/*/assets/` 대용량 바이너리 커밋 금지.

## 3. 고정 실행 절차 (Step-by-Step)
1. 먼저 [`docs/DOCUMENTATION_GUIDE.md`](../../../docs/DOCUMENTATION_GUIDE.md)의 작업 유형별 갱신 매트릭스를 확인하고 `..\plepa\.venv\Scripts\python.exe scripts/check_doc_sync.py --diff`로 영향 문서 후보를 확인합니다.
2. 변경 성격에 맞는 Active SSOT 서류를 갱신한 뒤 `check_doc_sync.py --strict`에 새 항목이 없는지 확인합니다.
3. Gemini 노트북 최신화를 위해 `..\plepa\.venv\Scripts\python.exe scripts/export_context.py`를 실행합니다. (`install_git_hooks.py --install` 활성 시 `post-commit`에서 자동 갱신)
4. `git status -s` 점검 및 전체 검증 통과 후 성격별 분할 커밋(`feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`)과 `git push origin anima`를 수행합니다(사용자가 맡겼을 때만). 내가 바꾸지 않은 파일은 커밋에 넣지 않습니다.

## 4. 필수 종료 검증 커맨드 (Gate)
```powershell
..\plepa\.venv\Scripts\python.exe scripts/check_doc_sync.py --diff
..\plepa\.venv\Scripts\python.exe scripts/export_context.py
..\plepa\.venv\Scripts\python.exe -m pytest -q
git status -s
```
