# ControlNet으로 구도를 지정하는 일관성 이미지 제작법

> 대상: PLEPA 엔진(SDXL · ComfyUI 캐릭터 이미지 파이프라인)으로 2~3인 구도를 만드는 작업자·AI 에이전트
> 근거: PLEPA Safe 92차 구현과 실측 검증(2026-12-12 ~ 12-13)
> 표본: 조건당 4~8장. 아래 권장값은 **잠정**이며, 확정하려면 시드를 늘려 다시 확인해야 합니다.

---

## 0. 한 줄 요약

캐릭터 외형은 **프롬프트(캐릭터 JSON)**로, 인원·배치·자세는 **ControlNet 가이드 이미지**로 나눠 고정합니다.
포즈 DB 항목에 `controlnets` 슬롯을 적으면 그 포즈에만 ControlNet이 걸리고, 나머지 포즈는 기존과 똑같이 생성됩니다.

---

## 1. 왜 ControlNet이 필요한가

| 문제 | 프롬프트만 썼을 때 (실측) |
| :--- | :--- |
| 인원 수 | 3인 지정에 4명·5명이 나옴 (2/4만 정확) |
| 팔 자세 | "손 흔들기" 같은 자세를 0/8로 따라오지 않음 |
| 화각·방향 | 소파 장면은 발끝까지 안 잡힘(0/4), 침대 장면은 세로로 누움(0/4) |

텍스트 프롬프트에는 공간 배치를 고정할 수단이 없습니다. 그래서 위치·자세는 이미지로 지정합니다.

---

## 2. 준비물

### 2.1 모델 (가장 중요)

체크포인트가 **Illustrious / NoobAI 계열**이면 ControlNet도 **같은 계열 전용 모델**을 써야 합니다.

| 용도 | 모델 파일 (`ComfyUI/models/controlnet/`) | 원본 |
| :--- | :--- | :--- |
| OpenPose | `noob_openpose_pre.safetensors` | `Laxhar/noob_openpose` / `openpose_pre.safetensors` |
| Depth | `noob-sdxl-controlnet-depth-midas-v1-1.fp16.safetensors` | `Eugeoter/noob-sdxl-controlnet-depth_midas-v1-1` / `diffusion_pytorch_model.fp16.safetensors` |

- **SDXL 기본 계열용 Union 모델(xinsir `controlnet-union-sdxl-1.0` promax)은 쓰지 않습니다.** 같은 가이드·시드로 비교했더니 Union은 팔 자세를 0/8로 무시했고, noob 계열은 7/8로 따라왔습니다. 원인은 가이드가 아니라 모델 계열 불일치였습니다.
- Depth는 fp16판을 씁니다. fp32판과 결과가 픽셀 단위로 같고(평균 차이 0.0), 디스크를 2.5GB 덜 씁니다. 다만 VRAM 최대 사용량은 줄지 않습니다.
- 받은 모델은 HF에 공개된 SHA-256 값과 대조합니다.

### 2.2 ComfyUI 노드

**ComfyUI 기본 노드만** 씁니다. 추가 노드를 설치할 필요가 없습니다.

```
CLIPTextEncode
  → (ControlNetLoader → [SetUnionControlNetType] → ControlNetApplyAdvanced) × 슬롯 수
  → KSampler
```

- 같은 모델 파일을 쓰는 슬롯끼리는 `ControlNetLoader`를 하나만 만듭니다.
- `ControlNetApplyAdvanced`에는 VAE도 연결합니다.
- `SetUnionControlNetType`은 `is_union: true`인 슬롯에만 붙습니다. noob 계열은 단일 모델이므로 붙지 않습니다.

---

## 3. 일관성을 지키는 역할 분담

| 고정할 것 | 담당 | 비고 |
| :--- | :--- | :--- |
| 얼굴·머리·의상·장신구 | 캐릭터 JSON 프롬프트 | 장신구는 `signature_accessories`로 분리 (91차) |
| 인원 수·위치·화각·팔다리 자세 | OpenPose 가이드 | 자세는 프롬프트에 적지 않아도 가이드만으로 따라옴 |
| 앞뒤 순서·가구 배치 | Depth 가이드 | 상체가 겹치는 2인 구도에서만 효과 확인 |
| 얼굴 품질 | FaceDetailer | ControlNet을 거치지 않은 **원래 프롬프트**로 다시 그림 |
| 비교 재현성 | 고정 시드 | 같은 시드로 끔/OpenPose/OpenPose+Depth를 나란히 비교 |

- **디테일러에는 ControlNet을 걸지 않습니다.** FaceDetailer·HandDetailer는 얼굴·손만 잘라 다시 그리는 단계라, 화면 전체 기준으로 만든 가이드 위치와 맞지 않습니다.
- 프롬프트에는 "누가 어떻게 생겼는지"를, 가이드에는 "어디에 어떤 자세로 있는지"를 둡니다. 다만 상호작용 태그(`hug from behind`, `sitting on couch`, `lying on bed` 등)는 프롬프트에도 함께 넣습니다.

---

## 4. 포즈 DB에 슬롯 적기

포즈 DB(`data/sdxl_pose_database.json`)의 포즈 항목에 선택 필드 `controlnets`를 추가합니다.

```json
"controlnets": [
  {"image": "data/controlnet/hug_back_pose.png",  "type": "openpose",
   "model": "noob_openpose_pre.safetensors", "strength": 0.55},
  {"image": "data/controlnet/hug_back_depth.png", "type": "depth",
   "model": "noob-sdxl-controlnet-depth-midas-v1-1.fp16.safetensors", "strength": 0.4}
]
```

| 필드 | 기본값 | 설명 |
| :--- | :--- | :--- |
| `image` | (필수) | 가이드 이미지. 절대 경로는 그대로 쓰고, 상대 경로는 저장소 루트 → `data/` 순서로 찾음 |
| `type` | `openpose` | `openpose` / `depth` / `canny` / `lineart` / `scribble` / `normal` / `segment` / `tile` 등 |
| `model` | 없음 | 없으면 CLI의 `--controlnet-model` 값을 씀 |
| `is_union` | `false` | Union 모델일 때만 `true` |
| `strength` | `0.65` | 허용 범위 0~2 |
| `start_percent` | `0.0` | 적용 시작 구간 |
| `end_percent` | `0.65` | 적용 끝 구간 (start보다 커야 함) |

### 4.1 안전 장치 (슬롯 단위 폴백)

아래 경우에는 경고(`[경고] ControlNet #포즈코드`)를 남기고 **그 슬롯만** 뺍니다. 남은 슬롯이 없으면 그 포즈는 일반 생성으로 진행하고, 배치는 멈추지 않습니다.

- 이미지 파일 없음
- 모델 미설정
- 적용 구간 오류(start ≥ end)
- strength가 0~2 밖
- 업로드 실패
- 전역 배율을 곱한 강도가 0

**주의:** 모델 파일이 실제로 설치돼 있는지는 미리 검사하지 않습니다. 이름이 틀리면 ComfyUI가 거부해 그 장이 생성 실패로 기록됩니다.

### 4.2 CLI·GUI 옵션

| 옵션 | 기본값 | 역할 |
| :--- | :--- | :--- |
| `--controlnet` / `--no-controlnet` | 켬 | 슬롯이 정의된 포즈에만 작동 |
| `--controlnet-model` | 없음 | 슬롯에 `model`이 없을 때 쓸 기본 모델 |
| `--controlnet-strength-scale` | `1.0` (0~2) | 모든 슬롯 strength에 곱하는 배율 |

GUI는 `GENERATION_OPTION_SPECS`를 읽어 같은 옵션을 자동으로 표시합니다. 실제로 적용된 슬롯은 `_batch_manifest.json`의 각 항목에 `controlnets`로 기록되고, 적용되지 않은 항목은 `null`입니다.

---

## 5. 가이드 이미지 만들기

### 5.1 공통 규칙

- **가이드 해상도는 생성 해상도와 비율을 맞춥니다** (예: 세로 832×1216, 가로 1216×832). 비율이 다르면 ComfyUI가 늘려 맞추면서 배치가 틀어집니다.
- 한 구도에 OpenPose와 Depth를 같이 쓸 때는 **두 이미지가 같은 좌표계**여야 합니다. 같은 관절 좌표에서 둘 다 그리는 방식이 안전합니다.
- 함께 제공한 `scripts/render_controlnet_guides.py`는 관절 좌표만 적으면 두 이미지를 한 번에 그리는 예시 스크립트입니다.

### 5.2 OpenPose 가이드 (controlnet_aux 규격)

- **골격:** COCO-18 관절 (nose, neck, 좌우 어깨·팔꿈치·손목·골반·무릎·발목, 좌우 눈·귀).
- **색:** 표준 18색. 뼈대는 색 × 0.6, 관절점은 원색.
- **굵기:** 짧은 변 512px 기준 뼈대 굵기 4, 관절 반지름 4를 실제 크기로 환산합니다. 짧은 변이 832px이면 **약 13px**입니다.
- 뼈대는 직선이 아니라 **타원**으로 그립니다 (controlnet_aux와 같은 방식).
- 바탕은 검정입니다.
- 눈·귀 좌표는 코→목 방향을 기준으로 만들면 머리 기울기가 자연스럽게 반영됩니다.
- **참고:** WD14 태거의 `waving`·`arm up` 점수는 팔을 올린 이미지에서도 0이었습니다. 자세가 맞았는지는 눈으로 판정합니다.

### 5.3 Depth 가이드 (명암 층)

MiDaS 전처리기 없이 **밝을수록 가까운 실루엣**을 직접 그리고, 가우시안 블러(반경 3)로 경계를 부드럽게 합니다.

| 층 | 밝기(0~255) |
| :--- | :---: |
| 다른 사람 앞을 지나는 팔·카메라 쪽으로 나온 다리 | 240~250 |
| 앞 인물 | 200~225 |
| 뒤 인물 | 140~175 |
| 소파·침대·베개 | 60~95 |
| 배경 | 0 |

---

## 6. 구도별 권장 설정 (잠정)

| 구도 | 권장 | 근거 (각 4장) |
| :--- | :--- | :--- |
| 단일 인물 자세 | OpenPose 0.65 | 팔 올림 자세 7/8 |
| 2~3인이 서 있는 기본 배치 | OpenPose 0.55 + Depth 0.4 | 인원 8/8, 팔 8/8 |
| 상체가 겹치는 2인 (뒤에서 끌어안기) | OpenPose 0.55 + Depth 0.4 | 가이드 배치 3/4 (OpenPose만 2/4), 앞뒤 순서 3/4 |
| 소파에 나란히 앉기 | OpenPose 0.65 단독 | 화각 4/4. 단, 기대기 연출이 약해짐 (아래 참고) |
| 침대에 눕기 (위에서 본 구도) | OpenPose 0.65 단독 | 눕는 방향 4/4. Depth를 더하면 두 사람이 떨어져 누움 |

**strength를 1.0 이상으로 올리지 않습니다.** 1.0 / end 1.0에서는 스틱 피겨가 이미지에 그대로 그려졌습니다.

### 6.1 비용 (RTX 4060 Ti 8GB, FaceDetailer 켬)

| 조건 | 장당 시간 | 최대 VRAM |
| :--- | :---: | :---: |
| ControlNet 끔 | 약 27~28초 | 7,653MiB |
| OpenPose 1개 | 약 32~33초 | 7,699MiB |
| OpenPose + Depth | 약 37~38초 (+35%) | 7,696MiB |

최대 VRAM은 ControlNet을 꺼도 7.4~7.6GB였습니다. 대부분은 ComfyUI가 모델을 VRAM에 남겨 두는 몫으로 보입니다.

---

## 7. 작업 절차

1. **구도 설계:** 인원, 화면 비율, 화각(상반신 / 무릎 위 / 전신), 앞뒤 순서를 정합니다.
2. **관절 좌표 작성:** 생성 해상도 기준 픽셀 좌표로 사람마다 관절을 적습니다.
3. **가이드 렌더:** OpenPose PNG와 (필요하면) Depth PNG를 같은 좌표로 그립니다.
4. **포즈 DB 등록:** 가이드를 `data/controlnet/` 아래에 두고, 해당 포즈 항목에 `controlnets` 슬롯을 적습니다.
5. **고정 시드 비교:** 시드 4개 이상으로 끔 / OpenPose / OpenPose+Depth를 같은 프롬프트로 생성합니다.
6. **육안 판정:** 아래 항목을 시드별로 셉니다. 겹치는 부위는 2배로 확대해서 봅니다.
   - 인원 정확
   - 가이드 배치·화각 일치
   - 앞뒤 순서
   - 팔다리 융합 여부
   - 의도한 상호작용(기대기 등)이 살아 있는지
7. **조정:** 효과가 약하면 strength를 0.05씩 올리고, 연출이 죽으면 낮추거나 Depth를 뺍니다. 전체 배치를 한꺼번에 조절할 때는 `--controlnet-strength-scale`을 씁니다.

---

## 8. 알려진 한계 (아직 안 되는 것)

- **상대 몸 위를 지나는 팔**(예: 옆 사람 배 위로 팔 얹기)은 어떤 조건에서도 0/4였습니다.
- **ControlNet이 상호작용 연출을 약하게 만드는 부작용:** 소파 장면에서 프롬프트만 쓰면 4/4로 나오던 "어깨에 머리 기대기"가 ControlNet을 켜면 1~2/4로 줄었습니다. 가이드의 머리 기울기가 작았던 탓일 수도 있습니다 (미확인).
- **Depth의 앞뒤 효과:** 끌어안기 구도에서만 일부 보였습니다. 소파·침대에서는 확인되지 않았고, 침대에서는 오히려 몸을 떼어 놓는 쪽으로 작용했습니다.
- 3인 일부 시드(2002)에서 배경에 세로 막대·기둥이 생겼습니다. 원인은 모릅니다.
- 가이드를 ComfyUI `input/`에 **파일 이름만으로** 올립니다. 다른 폴더라도 이름이 같으면 덮어쓸 수 있으니, 가이드 파일 이름은 겹치지 않게 짓습니다.
- 4인 구도, 그리고 업스케일·HandDetailer를 함께 켠 조건은 측정하지 않았습니다. 8GB GPU에서는 남는 VRAM이 약 500MiB뿐이라 메모리 부족이 날 수 있습니다.
- 깊이 지도는 직접 그린 합성본입니다. 실제 MiDaS 출력과 계조가 다릅니다.
- **다인 구도(캐릭터별 영역 프롬프트와 함께 쓸 때):** 캐릭터 영역(`char_roles`)에 손잡기·포옹처럼 상대가 필요한 문구를 넣으면, 각 영역이 상대 손을 새로 그려 화면 가장자리 유령 팔이 생깁니다. 엔진이 이런 문구를 영역에서 자동으로 빼지만(`multi_char_roles.py`), 상호작용은 처음부터 장면 프롬프트에 쓰는 것이 안전합니다. 같은 시드 4장 기준으로 3인 측면 구도의 분열·추가 인물은 3/4 → 0/4로 줄었지만, 누운 손잡기 구도의 유령 팔은 2/4가 남았습니다 (84차).

---

## 9. 첨부

| 파일 | 내용 |
| :--- | :--- |
| `scripts/render_controlnet_guides.py` *(원본 `guides.py`)* | OpenPose(controlnet_aux 규격)와 Depth(명암 층) 가이드를 관절 좌표에서 그리는 예시·공용 모듈. 구도 A(뒤에서 끌어안기), B(3인 소파), C(2인 침대) 포함. 실행: `..\plepa\.venv\Scripts\python.exe scripts/render_controlnet_guides.py <출력폴더>` (Pillow 필요) |
| `guides_preview.jpg` | 제출 패키지 동봉 3종 구도 가이드 미리보기 |
