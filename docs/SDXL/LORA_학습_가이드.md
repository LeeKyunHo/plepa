# OC 캐릭터 SDXL LoRA 학습 가이드 (RTX 4060 Ti 8GB)

본 가이드는 저장소 밖의 별도 학습 환경(`C:\Users\rbsgh\lora_trainer`)에서 `kohya-ss/sd-scripts v0.13.1`을 사용해 상업용 오리지널 캐릭터(OC) LoRA를 준비·학습·평가하는 절차를 안내합니다.

> [!IMPORTANT]
> **상업 이용 전 베이스 모델 라이선스 확인 필수**
> - `anim8Draw_v70f.fp16.safetensors`는 **비공개 기술 파일럿 전용**입니다. 계보 및 상업 이용 허용 조건이 아직 확인되지 않았습니다.
> - NoobAI 계열 및 동일 라이선스 태그의 ControlNet은 비상업 조항이 포함될 수 있습니다. 판매·수익화 전에는 반드시 배포 페이지의 생성물 판매/LoRA 배포 조건을 확인하고, 불가할 경우 상업 허용 베이스로 재학습하세요.

---

## 1. 환경 분리 원칙
- 기존 `plepa\.venv`는 `torch 2.3.1`, `transformers 4.46.1`을 사용합니다.
- `sd-scripts v0.13.1`은 `PyTorch 2.6+` 및 최신 `transformers`를 요구하므로, 충돌 방지를 위해 반드시 저장소 밖 **`C:\Users\rbsgh\lora_trainer\.venv`**에 별도로 설치합니다.
- 모든 데이터셋·학습 결과·평가 시트는 공개 저장소 오염 방지를 위해 **저장소 밖 경로**(예: `C:\Users\rbsgh\lora_runs\<char>\`)에만 저장합니다.

## 2. 데이터셋 준비 (`scripts/prepare_lora_dataset.py`)
1. [`scripts/lora_tools/examples/character.example.json`](../../scripts/lora_tools/examples/character.example.json)을 복사해 캐릭터 설정 JSON을 만듭니다(`trigger_token`, `identity_tags_to_strip`, `always_keep_tags`, `drop_quality_tags`, `core_eval_tags`).
2. 먼저 `--dry-run`으로 캡션 분리 결과와 경고(저해상도·중복·미제거 외형 태그·단일 의상 40% 초과)를 확인합니다.
   ```powershell
   ..\plepa\.venv\Scripts\python.exe scripts/prepare_lora_dataset.py `
     --input-dir "C:\path\to\selected_15_to_25_images" `
     --char-config "C:\Users\rbsgh\lora_runs\oc1\char.json" `
     --out-dir "C:\Users\rbsgh\lora_runs\oc1\dataset" `
     --repeats 10 --dry-run
   ```
3. 이상이 없으면 `--dry-run`을 빼고 실행해 `<out_dir>\img\10_<trigger>` 폴더를 원자적으로 생성합니다.

## 3. 사전 점검 및 20-step 리허설 (`scripts/train_lora.py`)
학습 실행 전에는 **반드시 ComfyUI·Ollama 등 GPU 사용 프로세스를 종료**하세요.

```powershell
# 1) 설정 미리보기 (--dry-run)
..\plepa\.venv\Scripts\python.exe scripts/train_lora.py `
  --dataset-dir "C:\Users\rbsgh\lora_runs\oc1\dataset" `
  --output-dir "C:\Users\rbsgh\lora_runs\oc1\out" `
  --output-name "oc1_v1" --profile standard --dry-run

# 2) 실제 VRAM·속도 측정 리허설 (20 step)
..\plepa\.venv\Scripts\python.exe scripts/train_lora.py `
  --dataset-dir "C:\Users\rbsgh\lora_runs\oc1\dataset" `
  --output-dir "C:\Users\rbsgh\lora_runs\oc1\out_rehearsal" `
  --output-name "oc1_reh" --profile standard --rehearsal 20
```

- `run_metrics.json`의 `peak_vram_mib > 7600` 또는 `sec_per_step > 6.0`이면 Windows 공유 메모리 스필이 의심되므로 `--profile safe_fp8`(`fp8_base_unet = true`)로 전환하세요.

## 4. 본 학습 및 중단 재개
```powershell
# 본 학습 (기본 10 epoch, 2 epoch마다 저장, state 저장 활성)
..\plepa\.venv\Scripts\python.exe scripts/train_lora.py `
  --dataset-dir "C:\Users\rbsgh\lora_runs\oc1\dataset" `
  --output-dir "C:\Users\rbsgh\lora_runs\oc1\out" `
  --output-name "oc1_v1" --profile standard

# 중단 후 재개
..\plepa\.venv\Scripts\python.exe scripts/train_lora.py `
  --dataset-dir "C:\Users\rbsgh\lora_runs\oc1\dataset" `
  --output-dir "C:\Users\rbsgh\lora_runs\oc1\out" `
  --output-name "oc1_v1" --resume "C:\Users\rbsgh\lora_runs\oc1\out\oc1_v1-state"
```

> [!NOTE]
> `cache_text_encoder_outputs = true` 환경에서는 **`network_train_unet_only = true`**가 필수이며, 캡션 셔플 및 캡션 드롭아웃은 비활성화됩니다.

## 5. 에폭별 LoRA 비교 그리드 (`scripts/eval_lora_grid.py`)
1. 생성된 `oc1_v1-000004.safetensors` ~ `000010.safetensors`를 ComfyUI `models\loras\`에 복사합니다.
2. ComfyUI를 켠 뒤 동일 시드·4종 프롬프트(정면/측면/새 의상/전신) 비교 시트를 생성합니다.
   ```powershell
   ..\plepa\.venv\Scripts\python.exe scripts/eval_lora_grid.py `
     --lora-dir "C:\Users\rbsgh\ComfyUI_windows_portable\ComfyUI\models\loras" `
     --output-name "oc1_v1" `
     --char-config "C:\Users\rbsgh\lora_runs\oc1\char.json" `
     --out-dir "C:\Users\rbsgh\lora_runs\oc1\eval" `
     --epochs 4,6,8,10 --seeds 101,202,303
   ```

## 6. 통과 기준 (파일럿)
- OOM/NaN 0건, 최대 VRAM `<= 7,600 MiB`, 중단 후 재개 완료
- ComfyUI 미적용 LoRA 키 경고 0건
- `core_eval_tags` 검출 `10/12` 이상, 새 의상 `3/3`, 학습 의상 고착 `0건`
- 육안 판정 "같은 인물" `10/12` 이상인 것 중 가장 이른 에폭 채택
