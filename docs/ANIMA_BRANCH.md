# 플에파-애니마 안내 (anima 브랜치)

이 폴더는 플에파를 애니마(Anima) 모델용으로 나눈 판입니다. SDXL 판은 `main` 브랜치와 `plepa` 폴더에 그대로 있습니다.
**이 브랜치의 기본 엔진은 애니마입니다. SDXL로 되돌리지 마십시오.** 다른 문서에 "SDXL 단일"이라고 적힌 내용은 `main`에서 이어받은 설명이며, 엔진에 관해서는 이 문서가 우선합니다.

## 1. 두 판의 차이

| | SDXL 판 | 애니마 판 |
|---|---|---|
| 브랜치 | `main` | `anima` |
| 화면 주소 | 8080 포트 | 8090 포트 |
| 설정, 결과 이미지 | 폴더별로 따로 저장 | 폴더별로 따로 저장 |
| ComfyUI | 공용(8188) | 공용(8188). 동시에 생성하지 않기 |
| 파이썬 | `.venv` | 자체 `.venv`가 없으면 `..\plepa\.venv` 사용 |

## 2. 실행

```powershell
.\run_gui.bat
..\plepa\.venv\Scripts\python.exe batch_generator.py -r wardrobe_test -c kar -p 000 --out-dir output/test
```

SDXL이 필요하면 `--engine sdxl`을 붙이거나 설정 화면에서 엔진을 바꿉니다.

## 3. 기본값

| 항목 | 값 |
|---|---|
| 체크포인트 | `UnholyDesireMixDarkSerenity_V3_Anima.safetensors` |
| 텍스트 인코더 / VAE | `qwen_3_06b_base.safetensors` / `qwen_image_vae.safetensors` |
| 스텝, CFG, 샘플러 | 30, 4.0, euler / simple |
| 크기 | 832x1216 (포즈에 따라 가로형 자동 전환은 SDXL 판과 같음) |

값의 우선순위는 명령에 직접 준 값, 작품의 `generation.json`(`anima_*`), 전역 설정(`anima_*`), 기본값 순서입니다. `sdxl_*` 설정은 애니마에 영향을 주지 않습니다.

## 4. 코드 구조

- 애니마 로직은 `plepa_engine/anima.py`에 모여 있습니다. 기존 파일에는 갈림길만 넣어 `main`의 수정분을 합치기 쉽게 했습니다.
- 포즈 DB와 캐릭터 JSON은 SDXL 판과 같은 형식입니다. SDXL 프롬프트를 조립한 뒤 마지막에 애니마용으로 바꿉니다: `BREAK` 제거, 중복 태그 제거, 품질 → 인원수 → 나머지 순서.
- 네거티브는 SDXL용 긴 문구 대신 짧은 문구를 씁니다. 오토코노코는 작은 가슴을 지키도록 큰 가슴을 막는 말을 더합니다.
- 이름에 `anima`가 없는 체크포인트는 생성 전에 막습니다. LoRA도 파일 이름에 `anima`가 있어야 적용되며, 나머지는 안내하고 뺍니다.

## 5. 진행 상태

- [x] 1단계: 폴더 분리와 1인 생성
- [ ] 2단계: 2~3인 구도와 깊이 가이드(`anima-lllite-depth-1`). 지금은 다인 포즈를 건너뜁니다.
- [ ] 3단계: 캐릭터 LoRA를 애니마용으로 학습
- [ ] 4단계: 얼굴 보정과 대량 생성 검증. 지금은 얼굴·손 보정을 적용하지 않습니다.

IP-Adapter, FreeU, CLIP skip, SDXL ControlNet은 애니마에서 쓰지 않습니다.
