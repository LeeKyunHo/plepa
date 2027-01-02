# `scripts/` 도구 안내

모두 `..\plepa\.venv\Scripts\python.exe scripts\<이름>`으로 실행합니다.

## 1. 그림 만들고 고치기

| 스크립트 | 하는 일 |
|---|---|
| `check_prompt.py` | 뽑기 전에 피할 말을 찾고 최종 문구를 보여 줌 |
| `review_sheet.py` | 그림을 4장씩 묶어 전체·얼굴·손을 한 장에 담음 |
| `compare_anima.py` | 같은 시드로 한 가지만 바꾼 그림을 나란히 뽑음 |
| `build_pose_grades.py` | 포즈 시험 결과를 더하고(`--add U12 5/6`) 등급표를 다시 만듦 |
| `pose_guide.py` | 관절 설계나 그림 한 장으로 2~3인 포즈의 깊이 그림과 영역을 만듦 |
| `import_anima_poses.py` | 외부 다인 포즈를 `data/anima_poses`로 가져옴 |
| `render_story.py` | 이야기 파일 순서대로 여러 캐릭터를 뽑음 |
| `face_mole_tool.py` | 얼굴 점 위치를 재고 미리 찍어 봄 |
| `convert_anima_29b.py` | 애니마 2B용 LoRA와 깊이 가이드를 2.9B용으로 바꾼 사본을 만듦 |
| `plepa_upscaler.py` | 4배 업스케일 |
| `sync_assets_legacy.py` | 겹치는 기존 에셋을 `_legacy/<보낸날짜>/`로 이동한 뒤 새 이미지를 반영(SHA-256 동일 건 건너뜀, `*_origin` 보호) |
| `scan_censor_ledger.py` | 미학습 캐릭터 원본(`*_origin`)을 탐지기 A+B(`conf=0.05`)로 스캔해 Case A 분모와 후보 장부·마스크·크롭을 생성 |
| `eval_censor_verifier.py` | 라벨링된 후보 장부로 5가지 판정 방식(사전확률·DINOv2·WD-SwinV2 융합)을 캐릭터 단위(LOCO) 비교 평가 |
| `train_censor_verifier.py` | M5A(DINOv2-small + 신호 융합) 검증기 번들을 학습·저장하고 실제 샘플 5건 스모크 추론을 점검 |

## 2. 점검

| 스크립트 | 하는 일 |
|---|---|
| `check_folder.py` | 복사한 폴더의 끊긴 연결(포트, 파이썬, 모델, 문서 링크)을 찾음 |
| `check_doc_sync.py` | 문서의 끊긴 경로와 옛 표현을 찾음. 규칙은 `doc_sync_rules.py`, `doc_claim_rules.py`, `doc_facts.py` |
| `audit_asset_alignment.py` | 포즈 자료와 그림 파일의 이름, 누락을 대조. 도우미는 `audit_alignment_helpers.py` |
| `validate_genit_work.py` | 젠잇 원고 점검. 규칙은 `validate_genit_rules.py`, 8탭은 `validate_genit_tabs8.py` |
| `validate_novelchat_work.py` | 노벨챗 원고 점검 |
| `novelchat_asset_mapper.py` | 노벨챗에 올릴 그림을 고르고 묶음 |

## 3. 운영과 협업

| 스크립트 | 하는 일 |
|---|---|
| `start_remote.py` | 웹 화면과 원격 접속을 켬 |
| `export_context.py` | 다른 AI에게 줄 요약 5개를 `context_snapshot/`에 만듦. 부품은 `context_exporter/` |
| `install_git_hooks.py` | 커밋 뒤 요약을 자동으로 새로 만드는 훅을 설치하거나 뺌 |
| `ask_claude.py`, `delegate_claude.py` | Claude에게 자문이나 초안을 요청. 부품은 `claude_bridge/` |
