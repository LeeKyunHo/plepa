# 📂 PLEPA `scripts/` 디렉토리 안내 (Wave 5-B 계층 정리 + 브리지/LoRA/검증기 확장)

## 1. 루트 활성 운영 CLI (Production CLIs — 전 모듈 `<=350L` / `<=120L`, 총 30개)
| 스크립트 | 역할 |
| :--- | :--- |
| `export_context.py` + `context_exporter/` | Gemini 노트북·인계용 `context_snapshot/` 5종 번들 추출기 |
| `check_doc_sync.py` + `doc_sync_rules.py` | Active SSOT 서류 경로·키워드·ADR·가드 정합성 드리프트 감지기 (`--diff` / `--fix` / `--strict` / `--json`) |
| `doc_facts.py` + `doc_claim_rules.py` | `--strict` 전용 표준 라이브러리 실측 사실 수집기(AST 옵션·포즈 DB·스킬·줄 수) 및 수치/양방향 색인 검증 규칙 |
| `check_folder.py` | 폴더를 새로 복사했을 때 끊긴 연결(포트·파이썬·모델·문서 링크)을 찾는 점검 CLI. 고치지는 않음 |
| `install_git_hooks.py` | 로컬 Git 훅(`post-commit`) 자동 스냅샷 갱신 훅 설치/제거 CLI (옵트인) |
| `ask_claude.py` + `claude_bridge/` | Claude Code 읽기 전용 기술 자문 브리지 (구독 OAuth 검증·물리 복사 격리·근거 라인 검증) |
| `delegate_claude.py` + `claude_bridge/` | Claude Code 격리 스테이징 구현 위임 브리지 (`%TEMP%` 물리 복사·`patch.diff` 산출·메인 트리 비오염) |
| `prepare_lora_dataset.py` + `lora_tools/` | OC SDXL LoRA 데이터셋 준비 CLI (WD14 일반 태그 필터링·외형/의상 분리 캡션·중복 점검) |
| `train_lora.py` + `lora_tools/` | 8GB VRAM `sd-scripts` 별도 venv SDXL LoRA 학습 실행기 (`standard`/`safe_fp8`, 리허설·VRAM 계측) |
| `eval_lora_grid.py` + `lora_tools/` | 에폭별 OC LoRA ComfyUI 동일 시드 비교 시트 생성 및 핵심 태그 정량 채점 CLI |
| `start_remote.py` | 8090 NiceGUI 웹 스튜디오 + Cloudflared 보안 원격 터널 기동 |
| `validate_genit_work.py` + `validate_genit_rules.py` | Gen-IT v2.2/v3.0 5탭·8탭 완성본 스마트 해시·에셋 정합성 검증기 |
| `validate_genit_tabs8.py` | Gen-IT 8탭 구조 전용 파싱·글자 수·필드 검증 헬퍼 |
| `validate_novelchat_work.py` + `novelchat_asset_mapper.py` | 노벨챗 6탭 원고·500장 에셋 매핑 검증/매핑 CLI |
| `audit_asset_alignment.py` + `audit_alignment_helpers.py` | 포즈 DB ↔ 에셋 라벨·누락·고아 전수 정합성 감사 CLI |
| `audit_sector_assets.py` | 6대 섹터별 검열·`_origin` 백업·Auto-QC 감사 CLI |
| `import_anima_poses.py` | 외부 다인 포즈 라이브러리를 애니마용 `data/anima_poses`로 가져오는 CLI (기존 코드 유지) |
| `render_controlnet_guides.py` | OpenPose(`controlnet_aux` 규격)·Depth 명암 층 ControlNet 가이드 렌더러 |
| `make_references.py` | 포즈 팩 작품의 캐릭터·의상별 IP-Adapter 레퍼런스(`references/{prefix}_{의상}.webp`) 생성 CLI |
| `render_story.py` | 이야기 파일(JSON) 순서대로 여러 캐릭터의 애니마 그림을 뽑고 읽기 페이지·인물별 검수 시트를 만드는 CLI |
| `convert_anima_29b.py` | 애니마 2B용 LoRA·깊이 가이드의 블록 번호를 2.9B용으로 옮긴 사본을 만드는 CLI |
| `compare_anima.py` | 같은 시드로 한 가지만 바꾼 애니마 그림을 나란히 뽑고 기록 틀을 만드는 비교 시험 CLI |
| `build_pose_grades.py` | 포즈 시험 결과를 `data/anima_poses/grades.json`에 더하고(`--add U12 5/6`) `docs/애니마/포즈_등급표.md`를 다시 만드는 CLI |
| `check_prompt.py` | 뽑기 전에 캐릭터·포즈 문구에서 피할 말을 찾고 최종 문구를 보여 주는 CLI |
| `pose_guide.py` | 관절 설계(`data/anima_poses/sketches`)나 잘 나온 그림 한 장으로 다인 포즈의 깊이 그림과 사람별 영역을 만드는 CLI |
| `review_sheet.py` | 생성한 그림을 4장씩 묶어 전체·얼굴·손을 한 장에 담는 판정용 시트 CLI |
| `face_mole_tool.py` | 얼굴 점 위치 재기(`measure`)와 이미 뽑은 그림에 미리 찍어 보기(`preview`) CLI |
| `plepa_upscaler.py` | 단독 4x AI 업스케일 CLI 래퍼 |
| `sync_to_kiro.py` | 레거시 `kiro` 덮어쓰기 브릿지 (**기본 `exit 2` 차단, `--force-unsafe` 전용**) |

## 2. 공용 하위 패키지 및 목적별 격리 디렉토리
- **`scripts/context_exporter/`**: `export_context.py` 분할 패키지 (5모듈)
- **`scripts/claude_bridge/`**: `ask_claude.py`/`delegate_claude.py` 공용 가드(`common.py`), JSON 스키마 및 차단 설정(`deny_settings.json`, `delegate_deny_settings.json`)
- **`scripts/lora_tools/`**: OC SDXL LoRA 캡션 분리·데이터셋 점검·TOML 생성·비교 그리드 모듈 및 예시 JSON
- **`scripts/ml/`**: YOLO11s-seg 검열 모델 학습/데이터셋 추출/정량 평가 (`extract_censor_seg_dataset.py`, `train_censor_seg.py`, `benchmark_censor_metrics.py`)
- **`scripts/benchmarks/`**: 화풍·검열·야간감사 일회성 실험 및 HTML 갤러리 생성기 10종
- **`scripts/archive/`**: 은퇴한 구형 `:8085` 뷰어·마이그레이션 스크립트 (`generate_inspection_viewer.py`, `serve_benchmark_mobile.py`, `mobile_gallery.py` 등 — 현역 대체: `plepa_gui/pages/mobile_viewer.py` + `scripts/start_remote.py`)
