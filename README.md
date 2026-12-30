# ⚡ 플에파 (PLEPA: Prompt-Light Engine for Portrait Assets)

ComfyUI 로컬 API(`127.0.0.1:8188`)를 기반으로 캐릭터 챗봇용 2D 애니메이션 그림을 일관성 있게 대량 생산하는 **데이터 주도형 AI 에셋 파이프라인 & 웹 스튜디오**입니다.

> **이 브랜치는 플에파-애니마입니다.** 기본값, 포즈, 진행 상태는 [`docs/ANIMA_BRANCH.md`](docs/ANIMA_BRANCH.md)에 있습니다. 문서는 [`docs/README.md`](docs/README.md)에서 찾습니다. SDXL 판은 본진 `plepa` 폴더에 있습니다.

---

## 🚀 1. 프로젝트 개요 및 기술 스택

- **생성 엔진**: ComfyUI 로컬 API (`http://127.0.0.1:8188`).
- **애니마 기본값**: `NovaAnimeAL_v80_29B_Anima.safetensors` (`CFG 4.0`, `Steps 30`, `euler_ancestral / normal`)
- **애니마 포즈**: [`data/anima_poses/`](data/anima_poses) 124개. 목록과 성공률은 [`포즈_등급표.md`](docs/애니마/포즈_등급표.md)
- **하이브리드 최적 해상도**: `000~024` 세로형 (`832×1216`) / `025+` 가로형 (`1216×832`, `--width`/`--height` 지정 시 우선)
- **후처리**: 얼굴 점 찍기(`face_mole`), `4x-UltraSharp` 업스케일(선택)
- **번호 포즈: 본진과 함께 쓰는 자료 ([`data/sdxl_pose_database.json`](data/sdxl_pose_database.json))**:
  - 코어 DB `184`개 키(활성 `160`종 + 호환 보존 `24`종) · 포즈 단일 매핑 SSOT: **[`POSE_MAPPING.md`](POSE_MAPPING.md)**
- **지원 로스터 (`12`개)**: `campus`, `spy`, `oto`, `ykn`, `sns`, `maid`, `murim`, `school`, `hey`, `man`, `don`, `default`

---

## ⚙️ 2. 빠른 실행 (CLI & NiceGUI 웹 스튜디오)

### A. 웹 스튜디오 (`:8090`) & 원격 모바일 접속
```powershell
# PC 로컬 스튜디오 기동 (http://localhost:8090)
..\plepa\.venv\Scripts\python.exe -m plepa_gui.app

# 원격 모바일 터널 & 토큰 보안 URL 자동 발급 (/mobile?token=...)
..\plepa\.venv\Scripts\python.exe scripts/start_remote.py
```

### B. CLI 배치 생성 & 사전 무결성 검증
```powershell
# 등록 캐릭터 목록 및 로스터 사전 점검 (착의·누드·테마·매핑·문서 7단계 검증)
..\plepa\.venv\Scripts\python.exe batch_generator.py -r campus -l
..\plepa\.venv\Scripts\python.exe -m plepa_engine.precheck -r campus

# 범용 1인 포즈 / 잘 나오는 포즈만 / 2~3인 포즈
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p general --out-dir output/test
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p grade:A --out-dir output/test
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p P02,P05 --out-dir output/test

# 전체 계약·단위 회귀 테스트 (800+종) · 서류 정합성 엄격 검증 · Gemini 노트북 스냅샷 갱신
..\plepa\.venv\Scripts\python.exe -m pytest -q
..\plepa\.venv\Scripts\python.exe scripts/check_doc_sync.py --strict
..\plepa\.venv\Scripts\python.exe scripts/export_context.py
```

---

## 🏗️ 3. 핵심 아키텍처 요약

1. **7단계 프롬프트 Mutator 체인 ([`plepa_engine/pipeline/`](plepa_engine/pipeline/__init__.py) + [`prompt_pipeline.py`](plepa_engine/prompt_pipeline.py) 파사드)**:
   - `PoseTagPreparation` ➔ `PositiveAssembly` ➔ `NegativeBase` ➔ `DefectDefense` ➔ `TwoPersonMob` (`mob_tier 0~3` · `partner_pos` · 상안부 그림자 음영) ➔ `CompositionAntiDrift` ➔ `Sanitizer` ➔ 애니마 문구로 변환([`anima.py`](plepa_engine/anima.py)).
2. **CLI · Engine · GUI 삼위일체 동기화 (`Trinity Sync`)**:
   - `GENERATION_OPTION_SPECS` ↔ `GenerationParams` ↔ `batch_generator.py` CLI ↔ `plepa_gui` Web UI 자동 렌더링 ↔ AST·파서 정밀 계약 테스트(`tests/test_cli_gui_sync.py`, `tests/test_contract_guards.py`).
3. **NiceGUI 8대 탭 + 직접 고치기 (`plepa_gui`)**:
   - `/characters` · `/poses` · `/backgrounds` · `/pose-sets` · `/generate` · `/gallery` · `/mobile` · `/settings` + 공용 캔버스 리터치(`retouch_editor.py`) + `GenitExporter` (`1024×1536` 일괄 패키징).
4. **Antigravity 에이전트 레일 (`.agents/`) & 협업 도구**:
   - `PreToolUse` 물리 차단 Hook([`.agents/hooks.json`](.agents/hooks.json)) + **7종** 전담 스킬([`.agents/skills/`](.agents/skills))로 에셋 보호 및 검증 게이트 자동 강제.
   - Claude Code 자문/격리 위임 브리지(`scripts/ask_claude.py`, `scripts/delegate_claude.py`) 내장.

---

## 📁 4. 디렉토리 구조 (Active Layout)

```text
plepa_anima/
├── GEMINI.md               # 여기서 일하는 AI의 규칙
├── folder.env              # 폴더마다 다른 값(포트, 파이썬 위치)
├── batch_generator.py      # 명령줄 진입점
├── 사용법.txt              # 명령 모음
├── POSE_MAPPING.md         # 번호 포즈 표
├── data/
│   ├── anima_poses/        # 애니마 포즈, 깊이 가이드, 등급
│   ├── sdxl_pose_database.json  # 번호 포즈(본진과 같은 형식)
│   └── themes/             # 함께 쓰는 테마 의상
├── plepa_engine/
│   ├── anima*.py           # 애니마 문구, 작업 흐름, 포즈
│   ├── pipeline/           # 문구 조립
│   ├── qa_*.py             # 자동 검사
│   └── services/           # 명령줄과 화면이 함께 쓰는 기능
├── plepa_gui/              # 웹 화면과 API
├── scripts/                # 도구(scripts/README.md)
├── docs/                   # 문서(docs/README.md)
└── projects/{작품}/        # 캐릭터, 배경, 이벤트, 그림
```
