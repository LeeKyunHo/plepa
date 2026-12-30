---
name: plepa-pose-curator
description: >-
  Use this skill when adding or modifying Anima poses in data/anima_poses, or
  when adding, modifying, or renaming SDXL poses, prompt tags,
  mob_tier/partner_pos/mob_shadow flags, required_outfit slots, theme packs, or
  roster event poses in PLEPA.
---

# PLEPA Pose Curator (포즈 · 프롬프트 DB 전담)

**먼저 어느 엔진의 포즈인지 가릅니다.** `U`, `P`, `R`, `K`, `M`, `L` 코드는 애니마, 숫자 세 자리는 SDXL입니다.

## 0. 애니마 포즈 (이 폴더의 기본)
- 허용 파일: `data/anima_poses/`, `docs/ANIMA_BRANCH.md`, `docs/애니마/세계관_포즈_가이드.md`, `docs/애니마/애니마_다인포즈_제작가이드.md`
- 만드는 법: 1인은 [`세계관_포즈_가이드.md`](../../../docs/애니마/세계관_포즈_가이드.md), 2~3인은 [`어려운_포즈_제작법.md`](../../../docs/애니마/어려운_포즈_제작법.md).
- 새 포즈는 캐릭터 3명, 시드 2개로 6장을 보고 `grades.json`에 기록한 뒤 `scripts/build_pose_grades.py`로 표를 만듭니다.
- 자세가 어색하거나 대화에 쓸 일이 적으면 등록하지 않습니다.
- **아래 1~3절은 SDXL 포즈용입니다.** 애니마 상대역은 `faceless male`과 앞머리 문구로 눈을 가리므로 2절의 금지어를 적용하지 않습니다.
- 검증: `..\plepa\.venv\Scripts\python.exe -m pytest tests/test_anima_solo.py tests/test_anima_pairs.py tests/test_anima_worlds.py tests/test_anima_grades.py -q`

## 1. SDXL 허용 파일 (Whitelist)
- [`data/sdxl_pose_database.json`](../../../data/sdxl_pose_database.json) (단, 전체 열람 금지 — 타겟 라인 범위 250줄 이하 또는 Python 키 추출만 허용)
- [`data/themes/*.json`](../../../data/themes)
- `projects/*/events.json`
- [`POSE_MAPPING.md`](../../../POSE_MAPPING.md) (단일 포즈 매핑 SSOT)

## 2. 절대 금지 (Blacklist)
- `plepa_engine/` 파이프라인 코드 임의 수정 금지 (파이프라인 변경이 필요하면 `plepa-pipeline-qc-tuner` 사용).
- `data/legacy/` 및 `plepa_engine/legacy/`(FLUX 레거시) 열람·수정·동기화 금지.
- `projects/*/assets/` 및 `*_origin/` 기존 에셋 직접 읽기·수정·리네임·삭제 금지.
- 가중치 상한(긍정 `1.15`, 부정 `1.25`) 초과 입력 및 `bald`/`faceless`/앞머리 눈가림(`male hair over eyes`) 태그 사용 금지.
- 공용 섹션(`emotions`, `poses`, `romance`, `h_scenes`, `scenes_otokonoko`)에 `classroom`, `cafe setting` 등 로스터 종속 배경 하드코딩 금지.

## 3. 고정 실행 절차 (Step-by-Step)
1. 수정할 포즈 엔트리만 Python 스니펫으로 조회해 기존 의미·`mob_tier`·`partner_pos`·`mob_shadow`를 확인합니다.
2. 2인 포즈에서 파트너 머리가 프레임에 노출될 경우 [`docs/SDXL/캐릭터_포즈_제작_규칙.md`](../../../docs/SDXL/캐릭터_포즈_제작_규칙.md)에 따라 뒤통수·상안부 음영 + 주 캐릭터 눈 보호(여성 한정) + `negative_add` 눈/측면 차단 3종 세트를 반영합니다.
3. `data/sdxl_pose_database.json` 수정 직후 [`POSE_MAPPING.md`](../../../POSE_MAPPING.md)를 즉시 함께 갱신합니다.
4. `prompt_otokonoko` 대칭 또는 영향 범위를 확인한 뒤 종료 검증 커맨드를 실행합니다.

## 4. 필수 종료 검증 커맨드 (Gate)
```powershell
..\plepa\.venv\Scripts\python.exe -m pytest tests/test_pose_db_contracts.py tests/test_pose_doc_sync.py tests/test_prompt_pipeline.py -q
..\plepa\.venv\Scripts\python.exe -m plepa_engine.precheck -r campus
..\plepa\.venv\Scripts\python.exe -m plepa_engine.precheck -r spy
```
