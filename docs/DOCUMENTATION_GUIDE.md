# 📚 플에파(PLEPA) 문서 체계 & 작성 가이드 (Documentation SSOT Guide)

> 문서마다 무엇을 담고 언제 고치는지 정합니다. 새 문서는 아래 표에 등록합니다.

---

## 1. Diátaxis 4분할 활성 문서 인벤토리 (Active SSOT)

모든 **현행 활성(Active) 문서**는 아래 역할별로 단일 진실 공급원(SSOT)만 유지합니다. 쓰지 않게 된 문서는 지웁니다. 지난 내용은 Git 기록에 남습니다.

| 계층 | 문서 경로 | 핵심 역할 (Role) | 갱신 트리거 (언제 고치는가?) |
| :---: | :--- | :--- | :--- |
| **0. 최상위 헌법** | [`GEMINI.md`](../GEMINI.md) | 에이전트 언어·커밋·삼위일체·실증·승인·토큰·미니에이전트 규칙 | 개발 거버넌스·레일 규율 변경 시 |
| **0. 문서 입구** | [`README.md`](README.md) | 하려는 일과 폴더로 문서를 찾는 첫 화면 | 폴더 구조가 바뀔 때 |
| **0. 문서 헌법** | **[`DOCUMENTATION_GUIDE.md`](DOCUMENTATION_GUIDE.md)** | Active SSOT 인벤토리·작업별 매핑·Push 5단계 게이트·자동화 점검 루틴 | Active 문서 추가·이관·게이트 절차 변경 시 |
| **1. 실행·운영**<br>*(How-To)* | **[`README.md`](../README.md)** | 프로젝트 개요, 기본값, 핵심 4대 엔진 아키텍처, 폴더 트리 | 진입점/스택/테스트 대규모 변경 시 |
| **1. 실행·운영**<br>*(How-To)* | **[`사용법.txt`](../사용법.txt)** | 사용자 1순위 CLI 치트시트, 포즈 표현식, 원격/감사 명령 모음 | CLI 옵션·포즈 세트·실행 커맨드 변경 시 |
| **1. 실행·운영**<br>*(How-To)* | **[`RUNBOOK.md`](운영/RUNBOOK.md)** | 환경 구축, ComfyUI 커스텀 노드·모델 설치, 일일 운용/장애 대응 절차 | 실행 환경·모델·포트·API·장애 대처 변경 시 |
| **1. 실행·운영**<br>*(How-To)* | **[`GUI_GUIDE.md`](운영/GUI_GUIDE.md)** | NiceGUI 웹 스튜디오 **8대 탭**(`/characters`~`/settings`)·REST API 조작 매뉴얼 | 웹 GUI 페이지/버튼/액션 추가·수정 시 |
| **1. 실행·운영**<br>*(How-To)* | **[`REMOTE_INSPECTION_GUIDE.md`](운영/REMOTE_INSPECTION_GUIDE.md)** | `:8090/mobile` 단일 원격 터널·직접 고치기·원본 복원·FIFO 대기열 런북 | 모바일 뷰어·터널 인증·검수 API 변경 시 |
| **1. 실행·운영**<br>*(How-To)* | **[`새_폴더_복사_안내.md`](운영/새_폴더_복사_안내.md)** | 폴더를 새로 나누는 순서, 점검 도구, 복사하면서 겪은 문제 | 새로 복사하거나 끊긴 연결을 찾았을 때 |
| **1. 실행·운영**<br>*(How-To)* | **[`두_폴더_나눔_안내.md`](운영/두_폴더_나눔_안내.md)** | 본진과 합치지 않고 좋은 점을 옮기는 순서, 옮길 후보, 주고받은 기록 | 무엇을 옮기거나 옮길 후보가 생길 때 |
| **1. 실행·운영**<br>*(How-To)* | **[`ANIMA_BRANCH.md`](ANIMA_BRANCH.md)** | 애니마 판의 기본 엔진, 실행 방법, SDXL 판과의 차이, 단계별 진행 상태 | `anima` 브랜치의 엔진·설정·진행 단계가 바뀔 때 |
| **2. 포즈 SSOT**<br>*(Reference)* | **[`POSE_MAPPING.md`](../POSE_MAPPING.md)** | 전체 포즈(`000~202`)·라벨·모브·배경·deprecated 통합 **단일 포즈 매핑표** | **포즈 라벨·코드·프롬프트 추가/수정 시 (필수)** |
| **3. 개발 규격**<br>*(Reference)* | **[`플에파_기능명세.md`](플에파_기능명세.md)** | V3 데이터 흐름도, 문구 조립 순서, 코어 모듈 인터페이스 | 파이프라인·엔진·스키마 변경 시 |
| **3. 개발 규격**<br>*(Reference)* | **[`번호_포즈_규칙.md`](운영/번호_포즈_규칙.md)** | 번호 포즈, 작품 이벤트, 캐릭터 JSON, 배경 자료의 형식과 사전 점검 | 본진과 함께 쓰는 자료의 칸이나 점검이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`포즈_팩_안내.md`](운영/포즈_팩_안내.md)** | 작품 전용 포즈 목록의 형식과 버전 규칙 | 팩의 칸이나 불러오는 방식이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`캐릭터_조립법.md`](애니마/캐릭터_조립법.md)** | 캐릭터 문구를 적는 순서, 그림에 들어가는 칸, 피할 말, 채워 넣는 틀 | 피할 말이나 문구에 쓰이는 칸이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`포즈_제작법.md`](애니마/포즈_제작법.md)** | 포즈 종류 고르기, 문구 순서, 피할 말, 시험과 등급 적기, 여럿이 고칠 때의 규칙 | 포즈 자료 형식이나 등급 기준이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`프롬프트_거푸집.md`](애니마/프롬프트_거푸집.md)** | 캐릭터 문구의 칸 구조, 피부색·광택·몸매별 문구와 세기, 섞는 규칙 | 칸별 문구를 새로 재거나 기본 모델이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`문제_해결_방법.md`](애니마/문제_해결_방법.md)** | 그림 문제를 푸는 순서, 같은 시드 비교 도구, 기록 틀, 증상별로 볼 가이드, 해법 전에 채울 일곱 칸과 풀이 예시, AI끼리 의견이 다를 때 | 진단 순서나 비교 도구가 바뀔 때, 새로운 종류의 시험 실수를 했을 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`포즈_등급표.md`](애니마/포즈_등급표.md)** | 애니마 포즈의 성공률 등급과 확인할 곳, 등급으로 한꺼번에 뽑는 법(자동 생성) | `grades.json`에 시험 결과를 더했을 때 `build_pose_grades.py` 실행 |
| **3. 개발 규격**<br>*(Reference)* | **[`양산_수정_카드.md`](애니마/양산_수정_카드.md)** | 양산한 그림에서 아쉬운 한 장을 고치는 순서와 증상별 처방, 다른 AI에게 줄 요청문 | 새 증상을 풀었거나 처방의 근거가 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`어려운_포즈_제작법.md`](애니마/어려운_포즈_제작법.md)** | 두 사람이 붙는 새 구도를 관절 스케치로 만드는 순서, 스케치 규칙, 증상별로 고칠 곳 | 새 구도를 풀었거나 스케치 도구가 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`안티그래피티_학습지시서.md`](안티그래피티/안티그래피티_학습지시서.md)** | 그림을 맡기기 전에 읽을 것, 기억할 것, 상황별로 열 문서, 확인 질문 | 규칙이나 취향이 바뀌거나 가이드가 늘 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`안티그래피티_생성지시서.md`](안티그래피티/안티그래피티_생성지시서.md)** | 다른 AI에게 이미지 생성을 맡길 때 붙여 넣는 지시문, 작업 순서, 판정 기준 | 생성 순서나 판정 기준이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`안티그래피티_판정시험.md`](안티그래피티/안티그래피티_판정시험.md)** | 그림 판정을 맡기기 전에 모델의 눈을 시험하는 문제 6장과 합격 기준 | 문제를 새로 만들 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`안티그래피티_진단시험.md`](안티그래피티/안티그래피티_진단시험.md)** | 원인 찾기를 맡기기 전에 생각하는 방식을 시험하는 문제 5개와 합격 기준 | 문제를 새로 만들거나 `문제_해결_방법.md` 8~10절이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`안티그래피티_개선기록.md`](안티그래피티/안티그래피티_개선기록.md)** | 생성을 맡은 AI가 찾은 개선점과 실패한 시도, 승인 전 제안 | 생성 중 새 점을 발견할 때마다 |
| **3. 개발 규격**<br>*(Reference)* | **[`애니마_다인포즈_제작가이드.md`](애니마/애니마_다인포즈_제작가이드.md)** | 애니마 2~3인 포즈의 증상별 원인·해결 사례, 진단 순서, 새 포즈 확인 목록 | 다인 포즈에서 새 문제를 겪거나 해결했을 때, 포즈를 추가·제외할 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`애니마_LoRA_학습가이드.md`](애니마/애니마_LoRA_학습가이드.md)** | 애니마 캐릭터 LoRA의 자료 준비, 8GB 학습 설정, 플에파 적용법 | 학습 설정이나 결과가 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`점_후처리_가이드.md`](애니마/점_후처리_가이드.md)** | 눈물점 등 얼굴 점을 생성 뒤에 찍는 법, 위치 이름과 값, 새 위치 재는 법, 한계 | `face_mole` 위치·설정·판정 기준이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`세계관_포즈_가이드.md`](애니마/세계관_포즈_가이드.md)** | 판타지·현대 로맨스·느와르·사극 포즈를 쓰고 늘리는 법, 새 세계관 추가, 장소 문구 공식 | `data/anima_poses/worlds/` 구조·규칙이나 전용 포즈가 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`자동_검사_가이드.md`](애니마/자동_검사_가이드.md)** | 자동 검사가 보는 것과 못 보는 것, 측정 결과, 소품·예상 밖 규칙 늘리는 법 | 검사 항목·기준값이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`스토리_이미지_가이드.md`](애니마/스토리_이미지_가이드.md)** | 이야기 파일로 여러 캐릭터를 장면 순서대로 뽑는 법 | 이야기 파일 형식이나 배치 규칙이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`예정/애니마_코드_정리_계획.md`](예정/애니마_코드_정리_계획.md)** | 이어받은 코드의 정리 순서와 남은 일 | 단계를 끝내거나 방향이 바뀔 때 |
| **3. 개발 규격**<br>*(Reference)* | **[`예정/이미지_생성_시험_항목.md`](예정/이미지_생성_시험_항목.md)** | 아직 돌려 보지 않은 생성 팁 목록, 비교 방법 | 시험 항목을 더하거나 결과가 나올 때 |
| **3. 챗봇 제작**<br>*(Reference)* | **[`젠잇/제작법.md`](platforms/젠잇/제작법.md)** | Gen-IT v3.2 (8탭) 시스템·설정집·변수·JSX·템플릿 제작 표준 | Gen-IT 플랫폼 스펙·JSX 템플릿 변경 시 |
| **3. 챗봇 제작**<br>*(Reference)* | **[`베이비챗/제작법.md`](platforms/베이비챗/제작법.md)** | 베이비챗 v1.1 (7탭·위젯) 제작법 및 젠잇 이식 기준 | 베이비챗 스펙·위젯·정책 변경 시 |
| **3. 챗봇 제작**<br>*(Reference)* | **[`베이비챗/화면_기록.md`](platforms/베이비챗/화면_기록.md)** | 참고용: 베이비챗 이전 6탭 제작 화면 실측 기록 (위젯 탭 추가 전) | 화면 기록 보충 시 |
| **3. 챗봇 제작**<br>*(Reference)* | **[`노벨챗/제작법.md`](platforms/노벨챗/제작법.md)** | 노벨챗 6탭·500장 상한·`_` 자동 파싱·변수/상태창 제작 가이드 | 노벨챗 스펙·호출어 풀·패키징 규칙 변경 시 |
| **3. 챗봇 제작**<br>*(Reference)* | **[`노벨챗/템플릿.md`](platforms/노벨챗/템플릿.md)** | 노벨챗 6탭 다테마 표준 마스터 템플릿 | 노벨챗 템플릿 규격 변경 시 |
| **3. 챗봇 공통**<br>*(Architecture)* | **`docs/platforms/`** | 지금 볼 문서 표([`README.md`](platforms/README.md)), 공통 코어([`CORE_SPEC.md`](platforms/CORE_SPEC.md)), 어댑터(`genit_adapter.md`, `novelchat_adapter.md`, `ADAPTER_TEMPLATE.md`) | 신규 플랫폼 이식 또는 공통 스키마 변경 시 |
| **4. 결정·이력**<br>*(Log)* | **[`AI_HANDOVER_GUIDE.md`](AI_HANDOVER_GUIDE.md)** | 지금 지켜야 할 결정과 이유, 코드 위치 | 지켜야 할 결정이 생기거나 바뀔 때 |
| **4. 결정·이력**<br>*(Log)* | **[`개발일지.md`](개발일지.md)** | 코드와 폴더를 크게 바꾼 기록(최신순) | 큰 변경을 끝낼 때. 그림에서 알게 된 것은 `애니마/` 문서에 적음 |
| **5. 상용 완성본**<br>*(Deliverable)* | **`docs/platforms/젠잇/작품/`** | Gen-IT 상용 5·8탭 완성본 (`validate_genit_work.py`, `validate_genit_tabs8.py`) 및 `설계/` | 챗봇 대본/에셋/변수 수정 시 |
| **5. 상용 완성본**<br>*(Deliverable)* | **`docs/platforms/베이비챗/작품/`** | 베이비챗 완성본 (현재 `던전과주점_라이트판.md` v1.3) | 베이비챗 대본/위젯 수정 시 |
| **5. 상용 완성본**<br>*(Deliverable)* | **`docs/platforms/노벨챗/작품/`** | 노벨챗 6탭 완성본 (`validate_novelchat_work.py`) | 노벨챗 대본/에셋/호출어 풀 수정 시 |
| **5. 지난 버전**<br>*(Archive)* | **`docs/platforms/지난버전/`** | 구식·동결 플랫폼 문서 (`dungeon_tavern_v2.0_완성본.md` v2.8 줄 번호 근거 등) | 새 버전으로 대체할 때 이동 |

---

## 2. 작업 유형별 필수 문서 매핑 (Workflow Decision)

```mermaid
flowchart TD
    Start["작업 완료 (코드 / 포즈 / 설정 수정)"] --> CheckType{"변경 영역 판별"}
    CheckType -->|"아키텍처 / 엔진"| ADR["AI_HANDOVER_GUIDE.md (지켜야 할 결정)"]
    CheckType -->|"CLI 옵션 / 실행 명령 / GUI"| Ops["사용법.txt / RUNBOOK.md / GUI_GUIDE.md"]
    CheckType -->|"포즈 DB / 라벨 / 이벤트"| Pose["POSE_MAPPING.md (루트 단일 SSOT) + precheck"]
    CheckType -->|"규칙 / 파이프라인 스펙"| Spec["플에파_기능명세.md / 번호_포즈_규칙.md"]
    ADR & Ops & Pose & Spec --> DevLog["docs/개발일지.md (큰 변경만)"]
    DevLog --> Snapshot["scripts/export_context.py (노트북 5대 스냅샷 갱신)"]
    Snapshot --> Push["pytest & precheck 통과 -> 분할 커밋 -> git push"]
```

---

## 3. 문서 작성 표준 규격 (Playbook Format & Hygiene)

1. **`docs/개발일지.md`**: 최신 기록을 맨 위에 넣습니다. 무엇을 왜 했는지, 확인한 결과, 실패하거나 남은 것을 적습니다.
2. **`docs/AI_HANDOVER_GUIDE.md`**: 지금 유효한 결정만 둡니다. 바뀐 결정은 옛것을 지우고 새것만 적습니다.
3. **노트북 협업 스냅샷 동기화 (`scripts/export_context.py`)**:
   - 문서나 코어 아키텍처가 바뀌면 `..\plepa\.venv\Scripts\python.exe scripts/export_context.py`를 실행해 `context_snapshot/` 고정 5개 파일(`00_README_FOR_AI.md` ~ `30_TIER3_RUNTIME.md`, `50_REFACTORING_PLAN.md`)을 갱신합니다.
4. **기밀·안전 & 민감 어휘 차단 (`GEMINI.md` 2조)**:
   - 커밋 메시지·주석·문서 설명에 성인물·신체 부위·성적 행동 묘사 등 민감 어휘를 배제하고 중립·기술적 한국어를 사용합니다(포즈 라벨 자체는 DB 식별용 공식 명칭으로만 취급).

---

## 4. 작업 마무리 & Git Push 5단계 프로토콜 (Pre-Push Gate)

1. **[1단계] 매핑 가이드 확인**: 본 문서의 표를 기준으로 영향받는 Active 문서를 전부 식별합니다.
2. **[2단계] 서류 및 일지 갱신**: 해당 Active SSOT 문서를 갱신합니다. 큰 변경이면 `docs/개발일지.md`에도 적습니다.
3. **[3단계] 드리프트 검사 · 노트북 스냅샷 & 검증**:
   ```powershell
   ..\plepa\.venv\Scripts\python.exe scripts/check_doc_sync.py --diff
   ..\plepa\.venv\Scripts\python.exe scripts/check_doc_sync.py --strict
   ..\plepa\.venv\Scripts\python.exe scripts/export_context.py
   ..\plepa\.venv\Scripts\python.exe -m pytest -q
   ..\plepa\.venv\Scripts\python.exe -m plepa_engine.precheck -r campus
   ```
4. **[4단계] Git 상태 점검 & 논리적 분할 커밋**:
   - `git status -s`로 바이너리·생성 에셋(`output/`, `projects/*/assets/`) 미포함을 확인한 뒤 성격별(`feat:`, `fix:`, `refactor:`, `docs:`, `test:`, `chore:`) 분할 커밋을 수행합니다.
   - `..\plepa\.venv\Scripts\python.exe scripts/install_git_hooks.py --install` 활성화 시 커밋 직후 `post-commit` 훅이 `context_snapshot/` 5종을 자동 최신화합니다.
5. **[5단계] 푸시 및 클린 확인**: `git push origin anima` 후 `git status`의 `working tree clean` 상태를 확인합니다.

---

## 5. Antigravity Automation 주기 점검 프롬프트 (선택/권장)

주간 또는 작업 집중 기간에는 Antigravity Automation(`/schedule` 또는 `/automation`)에 아래 복붙 프롬프트를 등록해 서류 드리프트를 자동 감시할 수 있습니다:

> `..\plepa\.venv\Scripts\python.exe scripts/check_doc_sync.py --diff origin/anima` 및 `..\plepa\.venv\Scripts\python.exe scripts/check_doc_sync.py --strict`를 실행해 서류 드리프트가 발견되면 `docs/DOCUMENTATION_GUIDE.md` 매핑에 따라 수정 PR/패치 초안을 보고해 줘. (에셋 열람 금지, `--strict`가 0건이면 짧은 정상 보고만 출력)
