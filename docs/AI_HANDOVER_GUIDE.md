# 이어받는 AI를 위한 안내

애니마 폴더에서 **지금 지켜야 할 결정과 이유**입니다. 기본값과 포즈 상태는 [`ANIMA_BRANCH.md`](ANIMA_BRANCH.md), 일하는 규칙은 [`GEMINI.md`](../GEMINI.md)가 우선합니다.

## 1. 환경

- Windows 11, RTX 4060 Ti 8GB, 메모리 48GB. 파이썬은 `..\plepa\.venv`를 함께 씁니다.
- ComfyUI(`http://127.0.0.1:8188`)는 본진과 함께 씁니다. 끄거나 다시 켜지 않고, 두 폴더에서 동시에 생성하지 않습니다.

## 2. 지켜야 할 결정

| 결정 | 이유 |
|---|---|
| 본진과 합치지 않고 좋은 것만 나눔 | 엔진이 달라 합치면 서로의 기본값이 섞임. 방법은 [`두_폴더_나눔_안내.md`](운영/두_폴더_나눔_안내.md) |
| SDXL, FLUX 코드를 다시 넣지 않음. 검열은 별도 후처리로만 쓰고 생성 기본값은 끄기 | 쓰이지 않는 코드가 남아 있으면 옛 설명을 보고 잘못 고치게 됨. 필요하면 본진에서 작업 |
| 저장 형식은 그대로 둠(`sdxl_positive`, `sdxl_pose_database.json`, 팩의 `censor` 칸) | 캐릭터, 작품, 팩을 본진과 주고받기 위해. 쓰지 않는 칸도 지우지 않고 저장함 |
| 문구는 `pipeline/`이 조립하고 `anima.py`가 마지막에 바꿈 | 캐릭터와 포즈 자료를 한 벌로 쓰기 위해. 1인 그림의 네거티브는 `anima_profiles.py`의 짧은 문구를 씀 |
| 특정 포즈 번호, 캐릭터, 작품 이름을 새 코드에 박지 않음 | 포즈는 다른 AI와 함께 계속 늘어남. JSON의 칸으로 표현함 |
| 생성 옵션은 엔진, 명령줄, 화면, 테스트를 함께 고침 | 한쪽만 고치면 화면과 명령의 결과가 달라짐. `tests/test_cli_gui_sync.py`가 확인 |
| 생성은 모두 대기열(`GlobalJobManager`)을 거침 | 그래픽카드 메모리가 8GB라 겹치면 멈춤. 꺼져도 `.plepa_state/job_queue.json`에서 이어 함 |
| 파일은 임시로 쓴 뒤 한 번에 바꿔치기 | 저장 중에 꺼져도 원래 파일이 남음 |
| 직접 고치기 전 그림은 `{캐릭터}_origin`에 한 번만 보관 | `원본 복원`이 쓰는 파일. 다시 뽑으면 옛 원본은 `assets/_legacy/<날짜>/`로 옮기고, 검열 대상 포즈는 새 무검열본을 대신 넣음 |
| 파이썬 파일은 350줄, 함수는 120줄까지 | 다른 AI가 한 번에 읽을 수 있게. `tests/test_contract_guards.py`가 확인 |
| 원격 접속은 토큰이 있어야 열림 | 터널 주소가 밖에 공개됨. 토큰은 답변과 기록에 적지 않음 |

## 3. 코드가 있는 곳

| 찾는 것 | 위치 |
|---|---|
| 애니마 문구 변환, 모델별 값, 작업 흐름 | `plepa_engine/anima.py`, `plepa_engine/anima_profiles.py` |
| 1인, 2~3인, 세계관 포즈 | `plepa_engine/anima_solo.py`, `plepa_engine/anima_pairs.py`, `plepa_engine/anima_worlds.py` |
| 생성 순서 | `plepa_engine/services/generation/` |
| 자동 검사 | `plepa_engine/qa_*.py` |
| 화면과 API | `plepa_gui/` |

자세한 구조는 [`플에파_기능명세.md`](플에파_기능명세.md)에 있습니다.

## 4. 옛 결정이 궁금할 때

SDXL 시절의 결정과 작업 기록은 이 폴더에 두지 않습니다. 본진에서 봅니다.

```powershell
git show main:docs/AI_HANDOVER_GUIDE.md
git show main:docs/개발일지.md
```
