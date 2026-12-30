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

아래는 `--engine sdxl`로 작업할 때만 필요합니다.

* **SDXL 체크포인트 (`ComfyUI/models/checkpoints/`)**:
  - 기본 SSOT: `UnholyDesireMixSinisterAesthetic_V9_Illustrious.safetensors` (`CFG 4.0`, `Steps 28`, `dpmpp_2m / karras`)
  - 선택 프리셋: `waiIllustriousSDXL_v170.safetensors`, `loxsHEXMIX_hexmixV50.safetensors`, `ponyDiffusionV6XL.safetensors`
* **FaceDetailer / HandDetailer (`ComfyUI/models/ultralytics/bbox/`)**:
  - `face_yolov8m.pt` (필수), `hand_yolov8s.pt` (`--hand-detailer` 시)
* **Upscaler (`ComfyUI/models/upscale_models/`)**: `4x-UltraSharp.pth`
* **IP-Adapter (`--use-ref` 시)**: `ip-adapter-plus_sdxl_vit-h.safetensors` + `CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors`
* **필수 커스텀 노드**: `ComfyUI-Impact-Pack`, `ComfyUI_IPAdapter_plus` (사전 점검: `--check-comfy`)
* **로컬 Phase P2.5 검열 모델 (`models/` & 루트)**:
  - `models/censor_seg.pt` (Hold-out 클린 학습 YOLO11s-seg) + `sam2.1_s.pt` (자동 다운로드/로드) + `deepghs/anime_censor_detection`

---

## 2. 표준 운영 파이프라인 (Day-to-Day Operation)

### 2.1 작업 전·후 무결성 Gate (오프라인 필수 검증)
```powershell
# 1-a. 빠른 점검 (평소): 예시 작품(tests/sample_works)으로 프로그램 동작만 확인
..\plepa\.venv\Scripts\python.exe -m pytest -q -m "not works and not slow"

# 1-b. 작품 점검 (작품·완성본 문서를 고친 뒤): 실제 projects/·docs/genit 데이터 확인. 없는 이미지는 경고로만 표시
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

### 2.2 배치 생성 · 검열 표준 실행
```powershell
# 드라이런으로 프롬프트 및 파일명 점검 (디스크/매니페스트 무접촉)
..\plepa\.venv\Scripts\python.exe batch_generator.py -r campus -c aya -p sample10 --dry-run

# 실서버 생성 (하이브리드 해상도: 000~024 832x1216, 025+ 1216x832 / white_silhouette 검열)
..\plepa\.venv\Scripts\python.exe batch_generator.py -r campus -c aya -p sample10 --censor --deterministic-pose-seed

# 애니마 1인 범용 포즈: U01~U35, 전체는 -p general. 목록은 docs/ANIMA_BRANCH.md 5-1절
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p general --out-dir output/test

# 애니마 세계관 포즈: 전용은 fantasy, modern, noir, historical / 범용을 옮긴 것은 fantasy_general 등. docs/애니마/세계관_포즈_가이드.md
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p fantasy --out-dir output/test

# 애니마 2~3인 포즈: P01~P29, 전체는 -p pairs. 자세한 규칙은 docs/ANIMA_BRANCH.md 5절
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p P01,P05 --out-dir output/test

# SDXL 다인 포즈(139/209) 페어 생성: --co-char로 2번째 캐릭터 지정 (미지정 시 자동 스킵, -p all에는 미포함)
# 결과는 -c 캐릭터(aya) 폴더에 aya_yur_139_*.webp로 저장. 먼저 --dry-run으로 점검
..\plepa\.venv\Scripts\python.exe batch_generator.py -r campus -c aya -p 139 --co-char yur --dry-run

# 기존 원본({_origin}) 유지한 채 검열 마스크만 0.2초 일괄 재적용
..\plepa\.venv\Scripts\python.exe batch_generator.py -r oto --all-chars -p all --censor-only

# 에셋 정합성·2섹터 구조 전수 감사
..\plepa\.venv\Scripts\python.exe scripts/audit_asset_alignment.py --roster campus
..\plepa\.venv\Scripts\python.exe scripts/audit_sector_assets.py --roster campus
```

### 2.3 웹 스튜디오 & 원격 모바일 검수 서버 운용
```powershell
# A. PC 로컬 NiceGUI 스튜디오 (8대 탭 + 수동 터치 덧칠 + Genit 1024x1536 일괄 내보내기)
..\plepa\.venv\Scripts\python.exe -m plepa_gui.app

# B. 원격 스마트폰 접속 (8090 기동 + PLEPA_MOBILE_TOKEN 발급 + Cloudflare Tunnel URL 출력)
..\plepa\.venv\Scripts\python.exe scripts/start_remote.py

# (참고) 구형 `:8085` 뷰어는 은퇴 후 아카이브로 이관되었습니다. 정식 대체 경로는 위 B(`start_remote.py` + `/mobile`)입니다.
```

### 2.4 Claude 협업 브리지 & OC SDXL LoRA 운영
```powershell
# Claude Code 읽기 전용 자문 / 격리 스테이징 위임 (구독 OAuth 전용, 일일 한도 20회/$6.00)
..\plepa\.venv\Scripts\python.exe scripts/ask_claude.py handoff/requests/<id>.json
..\plepa\.venv\Scripts\python.exe scripts/delegate_claude.py handoff/requests/<id>.json

# OC SDXL LoRA 데이터셋 준비 / 8GB VRAM 리허설·학습 / 에폭 비교 그리드 (상세: docs/SDXL/LORA_학습_가이드.md)
..\plepa\.venv\Scripts\python.exe scripts/prepare_lora_dataset.py --input-dir <raw> --char-config <char.json> --out-dir <ds> --dry-run
..\plepa\.venv\Scripts\python.exe scripts/train_lora.py --dataset-dir <ds> --output-dir <out> --output-name <name> --profile safe_fp8 --rehearsal 20
..\plepa\.venv\Scripts\python.exe scripts/eval_lora_grid.py --lora-dir <out> --char-config <char.json> --out-dir <eval> --epochs 6,8,10,12
```

### 2.5 Gemini 노트북 상시 싱크 (`scripts/export_context.py`)
```powershell
# context_snapshot/ 내 고정 5개 파일 (00~30 + 50_REFACTORING_PLAN.md) 자동 덮어쓰기 & 구파일 정리
..\plepa\.venv\Scripts\python.exe scripts/export_context.py
```
- **노트북 워크플로우**: `context_snapshot/` 5개 고정 파일을 NotebookLM/Gemini 소스로 유지하면, 덮어쓰기 후 소스 새로고침만으로 전체 코드맵·헌법·Wave 리팩토링 현황이 즉시 동기화됩니다.
- **형제 레포(`kiro`) 안내**: [`scripts/sync_to_kiro.py`](../../scripts/sync_to_kiro.py)는 최신 Kiro(Wave 0~4 / P1~P4) 덮어쓰기 파손을 막기 위해 기본 실행이 차단(`exit 2`, `--force-unsafe` 전용)되어 있습니다. 필요한 기능은 수동 어댑팅으로 이식합니다.

---

## 3. 자주 발생하는 장애 대응 (Troubleshooting)

| 증상 | 근본 원인 | 즉시 조치 명령어 / 해법 |
| :--- | :--- | :--- |
| **`WinError 32` / 탐색기 파일 잠금** | Windows COM Surrogate(`dllhost.exe`)의 WebP 썸네일 점유 | `taskkill /f /im dllhost.exe` |
| **포트 `8090` 충돌** | 백그라운드 웹 서버/터널 프로세스 잔존 | `Get-NetTCPConnection -LocalPort 8090 -ErrorAction SilentlyContinue \| ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }` |
| **상단에 `⏸ 남은 작업 N건` 표시** | GUI가 도중에 꺼졌거나 ComfyUI 응답 없음·연속 실패로 일시정지 | ComfyUI를 켠 뒤 배지를 눌러 **이어 하기** (이미 만든 이미지는 건너뜀). 기록 파일은 `.plepa_state/job_queue.json` |
| **이미지가 있는데 누락·미생성으로 표시** | 팩 작품에서 번호는 같고 포즈 이름이 다른 옛 이미지 | 정상 동작. 현재 팩 포즈로 새로 생성하면 되고 옛 파일은 지워지지 않음 |
| **원격 `/mobile` 401/403 오류** | `PLEPA_MOBILE_TOKEN` 누락 또는 잘못된 Referer/Origin | `scripts/start_remote.py` 콘솔에 출력된 `?token=...` 전체 하이퍼링크로 재접속 |
| **검열 과다/누락 (P2.5 동결 이후)** | `ADR-99` 기준 임계치 동결 정책(예외 케이스) | 웹 `/gallery`·`/mobile`의 **`✏️ 터치 덧칠`**(0.5초 마스킹/지우개) 또는 **`🔄 원본`** 복원 사용 (임계치 임의 튜닝 금지) |
| **모브 남캐 눈/얼굴 노출 또는 헤어 이염** | `mob_tier 1/3` 또는 `events.json` 포즈 자체 음영/차단 누락 | [`캐릭터_포즈_제작_규칙.md`](../SDXL/캐릭터_포즈_제작_규칙.md)의 뒤통수·상안부 그림자 음영 3종 세트 직접 명기 (`bald`/`faceless`/앞머리 가림 금지) |
| **계약 테스트(`test_contract_guards.py`) 실패** | 모듈 `>350줄` / 함수 `>120줄` 초과 또는 레이어/CLI-GUI 불일치 | 함수 분리로 제한 준수 + `GENERATION_OPTION_SPECS`/`batch_generator.py` 4곳 삼위일체 동기화 |
| **`scripts/export_context.py` 후 `docs/AI_HANDOVER_GUIDE.md` 반영 누락** | 구 `context_snapshot/` 잔여 파일 존재 | Wave 2 이후 자동 정리됨 (`00_README_FOR_AI`, `10_TIER1`, `20_TIER2`, `30_TIER3`, `50_REFACTORING_PLAN`) |
