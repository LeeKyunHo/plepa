# 🛠️ 플에파(PLEPA) 운영 및 트러블슈팅 런북 (RUNBOOK)

> **목적**: 개발자·에이전트·다중 PC 이식 환경에서 플에파를 에러 없이 즉시 가동, 검증, 배포하기 위한 **실전 운영 절차서 (How-To)**입니다.

---

## 1. 환경 구축 & 필수 모델 체크리스트 (Fresh Setup)

### 1.1 Python 가상환경 & 의존성 검증
```powershell
# 이 폴더에는 .venv가 없어 ..\plepa의 것을 함께 씁니다. 패키지를 바꾸면 두 폴더에 모두 영향을 줍니다.
..\plepa\.venv\Scripts\python.exe -m pip install -r requirements.txt
..\plepa\.venv\Scripts\python.exe batch_generator.py --test
```

### 1.2 ComfyUI 필수 모델 & 확장팩 (`127.0.0.1:8188`)
* **애니마 (기본)**:
  - 체크포인트(`models/checkpoints/`): `NovaAnimeAL_v80_29B_Anima.safetensors`
  - 텍스트 인코더(`models/text_encoders/`)와 VAE(`models/vae/`): `qwen_3_06b_base.safetensors`, `qwen_image_vae.safetensors`
  - 설치 확인: `..\plepa\.venv\Scripts\python.exe scripts/check_folder.py`

  - 2~3인 포즈 깊이 가이드에 필요한 노드: `ModelPatchLoader`, `AnimaLLLiteApply`
* **업스케일 (`--upscale`)**: `ComfyUI/models/upscale_models/4x-UltraSharp.pth`

---

## 2. 표준 운영 파이프라인 (Day-to-Day Operation)

### 2.1 작업 전·후 무결성 Gate (오프라인 필수 검증)
```powershell
# 1-a. 빠른 점검 (평소): 예시 작품(tests/sample_works)으로 프로그램 동작만 확인
..\plepa\.venv\Scripts\python.exe -m pytest -q -m "not works and not slow"

# 1-b. 작품 점검 (작품·완성본 문서를 고친 뒤): 실제 projects/·docs/platforms/젠잇/작품 데이터 확인. 없는 이미지는 경고로만 표시
..\plepa\.venv\Scripts\python.exe -m pytest -q -m works

# 1-c. 전체 점검 (커밋 전·큰 변경 뒤): 위 둘 + 오래 걸리는 테스트. 로컬 에셋 무변경 가드 포함
..\plepa\.venv\Scripts\python.exe -m pytest -q

# 2. 주요 활성 로스터 7단계 사전 점검 (착의/누드/테마/배경/POSE_MAPPING.md 동기화)
..\plepa\.venv\Scripts\python.exe -m plepa_engine.precheck -r campus
..\plepa\.venv\Scripts\python.exe -m plepa_engine.precheck -r oto
..\plepa\.venv\Scripts\python.exe -m plepa_engine.precheck -r spy

# 3. Gen-IT 완성본(5탭·8탭) 무결성 검증 (설계서·보고서는 자동 제외, 없는 이미지는 오류)
..\plepa\.venv\Scripts\python.exe scripts/validate_genit_work.py --force

# 4. 서류 정합성 엄격 검증 (수치 주장·양방향 색인·RUNBOOK 금지 명령·줄 수 예산)
..\plepa\.venv\Scripts\python.exe scripts/check_doc_sync.py --strict
```

### 2.2 배치 생성
```powershell
# 장수와 파일 이름만 확인
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p general --dry-run

# 시험에서 잘 나온 포즈만
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p grade:A --out-dir output/test

# 애니마 1인 범용 포즈: U01~U57, 전체는 -p general. 목록은 docs/ANIMA_BRANCH.md 5-1절
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p general --out-dir output/test

# 애니마 세계관 포즈: 전용은 fantasy, modern, noir, historical / 범용을 옮긴 것은 fantasy_general 등. docs/애니마/세계관_포즈_가이드.md
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p fantasy --out-dir output/test

# 애니마 2~3인 포즈: P01~P29, 전체는 -p pairs. 자세한 규칙은 docs/ANIMA_BRANCH.md 5절
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p P01,P05 --out-dir output/test

# 에셋 정합성·2섹터 구조 전수 감사
..\plepa\.venv\Scripts\python.exe scripts/audit_asset_alignment.py --roster campus
```

### 2.3 웹 스튜디오 & 원격 모바일 검수 서버 운용
```powershell
# A. PC 로컬 NiceGUI 스튜디오 (8대 탭 + 직접 고치기 + Genit 1024x1536 일괄 내보내기)
..\plepa\.venv\Scripts\python.exe -m plepa_gui.app

# B. 원격 스마트폰 접속 (8090 기동 + PLEPA_MOBILE_TOKEN 발급 + Cloudflare Tunnel URL 출력)
..\plepa\.venv\Scripts\python.exe scripts/start_remote.py
```

### 2.4 Claude 협업 브리지
```powershell
# Claude Code 읽기 전용 자문 / 격리 스테이징 위임 (구독 OAuth 전용, 일일 한도 20회/$6.00)
..\plepa\.venv\Scripts\python.exe scripts/ask_claude.py handoff/requests/<id>.json
..\plepa\.venv\Scripts\python.exe scripts/delegate_claude.py handoff/requests/<id>.json
```

### 2.5 Gemini 노트북 상시 싱크 (`scripts/export_context.py`)
```powershell
# context_snapshot/ 내 고정 5개 파일 (00~30 + 50_REFACTORING_PLAN.md) 자동 덮어쓰기 & 구파일 정리
..\plepa\.venv\Scripts\python.exe scripts/export_context.py
```
- **노트북 워크플로우**: `context_snapshot/` 5개 고정 파일을 NotebookLM/Gemini 소스로 유지하면, 덮어쓰기 후 소스 새로고침만으로 코드 지도와 규칙이 즉시 동기화됩니다.

---

## 3. 자주 발생하는 장애 대응 (Troubleshooting)

| 증상 | 근본 원인 | 즉시 조치 명령어 / 해법 |
| :--- | :--- | :--- |
| **`WinError 32` / 탐색기 파일 잠금** | Windows COM Surrogate(`dllhost.exe`)의 WebP 썸네일 점유 | `taskkill /f /im dllhost.exe` |
| **포트 `8090` 충돌** | 백그라운드 웹 서버/터널 프로세스 잔존 | `Get-NetTCPConnection -LocalPort 8090 -ErrorAction SilentlyContinue \| ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }` |
| **상단에 `⏸ 남은 작업 N건` 표시** | GUI가 도중에 꺼졌거나 ComfyUI 응답 없음·연속 실패로 일시정지 | ComfyUI를 켠 뒤 배지를 눌러 **이어 하기** (이미 만든 이미지는 건너뜀). 기록 파일은 `.plepa_state/job_queue.json` |
| **이미지가 있는데 누락·미생성으로 표시** | 팩 작품에서 번호는 같고 포즈 이름이 다른 옛 이미지 | 정상 동작. 현재 팩 포즈로 새로 생성하면 되고 옛 파일은 지워지지 않음 |
| **원격 `/mobile` 401/403 오류** | `PLEPA_MOBILE_TOKEN` 누락 또는 잘못된 Referer/Origin | `scripts/start_remote.py` 콘솔에 출력된 `?token=...` 전체 하이퍼링크로 재접속 |
| **그림이 아쉬움** | 문구, 포즈, 시드 | [`양산_수정_카드.md`](../애니마/양산_수정_카드.md) |
| **계약 테스트(`test_contract_guards.py`) 실패** | 모듈 `>350줄` / 함수 `>120줄` 초과 또는 레이어/CLI-GUI 불일치 | 함수 분리로 제한 준수 + `GENERATION_OPTION_SPECS`/`batch_generator.py` 4곳 삼위일체 동기화 |
