# SDXL 전용 규칙 (`--engine sdxl`로 작업할 때만)

애니마 판(`anima` 브랜치)의 [`GEMINI.md`](../../GEMINI.md)에서 옮긴 규칙입니다. 문장은 그대로입니다. SDXL 판은 `main` 브랜치에서 관리합니다.
**애니마 포즈(`U`, `P`, `R`, `K`, `M`, `L` 코드)에는 적용하지 않습니다.** 특히 상대역 눈 가리기는 방식이 반대입니다. 애니마는 `faceless male`과 앞머리 문구로 가립니다.

- **FLUX 완전 배제 원칙 (Token Optimization)**:
  - FLUX 관련 파일(`data/legacy/`, `plepa_engine/legacy/`)은 일체 열람·수정하거나 동기화하지 마십시오. (토큰 낭비 및 불필요한 이중 작업 엄격 금지)
  - 모든 포즈 작업의 단일 진실 공급원(SSOT)은 오직 **`data/sdxl_pose_database.json`** 하나입니다.
- **포즈 매핑 문서 실시간 동기화 원칙 (Pose Mapping Sync Rule)**:
  - 포즈가 신규 추가되거나 라벨·프롬프트가 수정될 때는 단일 진실 공급원(SSOT)인 `data/sdxl_pose_database.json`뿐만 아니라, **루트의 [`POSE_MAPPING.md`](../../POSE_MAPPING.md) 단일 SSOT 문서를 반드시 함께 업데이트**하여 포즈 매핑 현황의 단일 정합성을 유지합니다. (구 `docs/POSE_MAPPING_V2.md`·`docs/POSE_CATALOG.md`는 아카이브 이관 완료)
- **실제 탐지와 폴백 앵커의 분리 보고 의무화**:
  - 탐지 모델(YOLO/SAM)이 실제로 객체를 검출하여 마스킹한 것과, 모델 탐지 실패로 앵커 좌표가 사후 주입(Fallback)된 건을 명확하게 분리하여 통계에 집계합니다.
  - 앵커 폴백이 실행된 건을 "모델이 정상 탐지했다"고 왜곡 보고하지 않으며, 폴백 마스크가 실제 대상을 정확히 가렸는지는 A4 육안 검수(컨택트시트)를 거치기 전까지 "완전 방어"로 단언하지 않습니다.
- **파이프라인 제약식(Constraint) 검증 불변식**:
  - 프롬프트 파이프라인의 가중치 상한(`clamp_sdxl_weights`: 긍정 1.15 / 부정 1.25)이나 태그 정제 규칙을 사전에 확인하여, 실제 엔진에서 클램핑되거나 무효화되는 수치를 마치 모델에 온전히 들어간 것처럼 착각하거나 과장하지 않습니다.
- **포즈 라벨/프롬프트 수정 시 문서 실시간 동기화 의무화**:
  - `data/sdxl_pose_database.json`의 프롬프트나 라벨이 변경될 때는 반드시 루트의 [`POSE_MAPPING.md`](../../POSE_MAPPING.md) 단일 SSOT 문서를 즉시 함께 업데이트하며, 미동기화 상태로 커밋/푸시하지 않습니다.
- **포즈 의미 훼손 및 충돌 주입 금지 (Semantic Preservation)**:
  - 포즈 프롬프트를 보강할 때는 해당 포즈의 원래 의도(사후 여운, 전희, 특정 체위, 단독/파트너 구도)를 반드시 먼저 정독하고 확인해야 하며, 카테고리 일괄 스크립트로 엉뚱한 자세나 충돌하는 모순 태그(예: 사후 씬에 결합 태그 주입 등)를 무차별 주입하지 않습니다.
- **남성 파트너 얼굴·눈 노출 차단 표준 준수 ([`docs/SDXL/캐릭터_포즈_제작_규칙.md`](캐릭터_포즈_제작_규칙.md#L189-L198))**:
  - 2인 포즈·이벤트를 신규 추가하거나 수정할 때는 `bald`/`faceless` 마네킹 태그와 주 캐릭터 이염 위험이 있는 앞머리 눈가림(`male hair over eyes`, `bangs covering eyes`)을 절대 사용하지 않습니다.
  - 화면 밖 크롭이 가능하면 `partner head out of frame`·`partner_pos`로 두부를 배제하고, **무릎베개·수유·가슴 파묻기(`#076`, `#120`, `#034` 등)처럼 남캐 머리가 프레임에 들어오는 포즈**(특히 `TwoPersonMobMutator`가 `_MOB_SHADOW_EYES_POS`·`_MOB_EYELESS_BANGS_NEG`를 자동 주입하지 않는 `mob_tier: 1 | 3` 또는 `events.json` 등)는 **포즈 엔트리에 직접** ① 뒤통수·상안부 그림자 음영(`back of dark-haired male head facing viewer`, `male head turned away from camera`, `shaded upper male face`, `shadow over male eyes`, `eyes obscured by shadow`, `no visible male eyes`), ② 주 캐릭터 눈 보호(`(clear visible female eyes:1.15)` — 여성 포즈 한정), ③ `negative_add` 눈·측면 얼굴 차단(`detailed male face, visible male eyes, detailed male eyes, visible male pupils, male eye, male side profile, male profile face, sideways male head, handsome male face, attractive male face, expressive male face, silver-haired male, blonde male`) 3종 세트를 명기하며 `SanitizerMutator` 충돌 상쇄가 없는지 확인합니다.
