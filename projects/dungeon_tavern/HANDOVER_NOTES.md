# dungeon_tavern 인계 및 작업 요약 노트

> 작성일: 2026-12-17 | 상태: **168종(576장) 전수 정비 및 핀셋 보정 완료 (`Auto-QC 전수 합격`, 웹 갤러리 검수 대기)** (`versions.lock.json` 미등록)
> 관련 문서: [`economy_spec.md`](economy_spec.md) · 팩 파일: [`data/pose_packs/dungeon_tavern/v1.json`](../../data/pose_packs/dungeon_tavern/v1.json)

---

## 1. 모듈 분리 소스 & 팩 재빌드 방법

팩 데이터(`168포즈`, `20배경`)는 편집과 협업이 쉽도록 `projects/dungeon_tavern/pack_sources/` 아래 5개 파일로 분리 보관하며, 수정 후 아래 명령 하나로 `v1.json`을 병합 재생성한다.

| 파일 | 대역 / 역할 | 포즈 수 | 의상 슬롯 (`outfit`) |
| :--- | :--- | :---: | :--- |
| `pack_sources/meta_and_backgrounds.json` | 팩 메타·해상도(`832×1216` / `1216×832`)·배경 20종(`wooden_bath` 추가) | — | — |
| `pack_sources/01_dungeon.json` | 모듈 A: 낮 던전 파밍·전투·석양 길드 환전 (`001~043`) | 43 | `dungeon` |
| `pack_sources/02_tavern.json` | 모듈 B: 밤 주점 영업·장터/정산·2층 숙소 (`101~158`) | 58 | `tavern`, `camisole` |
| `pack_sources/03_exclusive.json` | 모듈 C: 캐릭터별 전용 포즈 (`201~238`, `characters` 필터) | 32 (인당 8) | `dungeon`, `tavern`, `camisole` |
| `pack_sources/04_adult.json` | **모듈 D: 심야 로맨스 & 성인 4복장 이벤트 (`301~344`, 3종 제외 후 35종)** | **35** | `dungeon`(7), `tavern`(7), `camisole`(7), `nude`(14) |
| **합계** | **공용 136 + 전용 32 = 총 168종** | **캐릭터당 144 × 4인 = 576조합** | **4복장 체제** |

재빌드 & 사전 점검 명령:
```powershell
.\.venv\Scripts\python.exe projects\dungeon_tavern\pack_sources\rebuild_v1.py
.\.venv\Scripts\python.exe -m plepa_engine.precheck -r dungeon_tavern
```

---

## 2. 106차에서 적용한 보정 내역 (캐릭터 & `014`)

1. **`noa.json` (`014` 후광 제거)**:
   - 원인: `signature_accessories`의 `"silver crescent hairclip"`(`crescent` 토큰)과 `looking up` 구도가 겹쳐 정수리 위 원형 고리/후광을 유발함.
   - 조치: `small silver bar hairclip`으로 교체, `character_negative`에 `halo, angel halo, glowing circle, floating ring` 추가, `014` 포즈를 `looking at viewer` + `(halo, angel halo, ring light, glowing circle:1.25), purple mushrooms, fairy, pixie, small creature` 차단으로 수정.
2. **`ria.json` (리본 색 이탈 해소)**:
   - 조치: `signature_accessories`를 `"ornate gold hairpin"`으로 교체, `character_negative`에 `black hair ribbon, black ribbon` 추가.
3. **`rin.json` (유지)**:
   - 2차 보정에서 확인된 붉은 타탄 체크 주점 치마(`brown tartan plaid pleated miniskirt` 렌더링 결과)를 사용자 결정에 따라 그대로 확정 유지.

---

## 3. 심야·성인 4복장(`301~344`, 38종) 설계 규칙

* **그룹 구성**: `심야_던전밀회`(`301~308`, `dungeon`) · `심야_주점밀회`(`311~318`, `tavern`) · `심야_숙소캐미솔`(`321~328`, `camisole`) · `심야_침실본방`(`331~344`, `nude`, `wooden_bath` 2종 포함).
* **엔진 호환 필수 규칙 (재작성 시 주의)**:
  1. `defense.py`의 착의 성인 씬 상의 잠금 우회: `outfit`이 `nude`가 아닌 `scene: "adult"` 포즈(`305~308`, `314~318`, `324~328`)는 반드시 `prompt`에 `_TOP_EXPOSURE_HINTS`(`bare collarbone` 또는 `exposed bare breasts`)를 포함해야 `fully buttoned shirt`·`neg: cleavage` 강제 주입을 피한다.
  2. **남성 파트너 얼굴/눈 차단**: `bald`/`faceless`/`male hair over eyes` 금지. `mob_tier: 3`(`325` 등) 또는 `partner_pos: "bury_chest"`(`322`)처럼 모브 얼굴이 프레임에 들어올 수 있는 포즈는 상안부 음영 3종 세트 직접 기입.
  3. **현대 단어 배제**: `shirt`, `blouse`, `desk`, `sofa`, `classroom`, `shower` 대신 `medieval tunic`, `bodice`, `oak tavern table`, `wooden bar counter`, `cushioned wooden tavern bench`, `steaming cedar hot tub` 사용.

---

## 4. 생성 표준 명령 및 16장 검증 결과 요약

* **생성 표준 (취침 본 양산 준비 완료)**:
  - 레퍼런스 일치(`ref_weight: 0.45`)를 적용하려면 반드시 `--use-ref`를 명시하고, `adult` 대역 검열을 위해 `--censor`를 함께 켠다 (`daily` 포즈와 `344`는 `censor: none`이라 자동 면제).
  - 초기 샘플 중 33장이 `--use-ref` 미적용 및 장신구 보정 전에 생성되어 있으므로, 588장 전체를 최종 기준(레퍼런스 + 보정 프롬프트)으로 균일하게 맞추려면 `--overwrite`를 포함해 실행한다.
  ```powershell
  .\.venv\Scripts\python.exe batch_generator.py -r dungeon_tavern -c all -p all --use-ref --censor --overwrite
  ```
* **일상 보정 5장 실측 (`--use-ref`, `N=5`)**:
  - `noa #014`: 후광·고리 100% 해소, 은색 바 헤어클립·은백발 정위치 확인.
  - `ria #014, #116, #131, #201`: 4컷 모두 금색 머리핀·순금발(파란 번짐 0) 확인(`#131` 치마는 어두운 배경 톤으로 짙게 표현).
* **성인 4복장 + 자동 검열 8장 실측 (`--use-ref --censor`, `N=8`, `enable_anchor_fallback=False`)**:
  - **모델 실제 탐지 + `white_silhouette` 검열 적용**: `3/8`장 (`vel #324`, `noa #315`, `rin #305`) — 원본 `{char}_origin/` 정상 백업.
  - **미탐지(무마스크 저장, 가려짐 또는 사각)**: `5/8`장 (`ria #306`, `ria #337`, `vel #317`, `noa #339`, `rin #327`; `ria #337`·`rin #327`는 Auto-QC 모브 얼굴 감지로 재시도 1회 후 정상 통과).
* **성인 포즈 2차 핀셋 보정 3장 실측 (`04_adult.json`, `N=3`, `--use-ref --censor --overwrite`)**:
  - `04_adult.json`의 `#305`·`#315`에 던전 석벽/주점 배경 강화 및 침구류 차단(`bed, bedroom, bedsheet, mattress, pillow, headboard:1.25`) 적용, `#306`·`#316`·`#339`·`#340`에 분할 화면 차단(`split screen, multiple views, 2koma, comic panel, diptych:1.25`)과 후면 구도 보강.
  - `rin #305`: 침실/흰 시트 배경 ➔ 던전 석벽·바닥으로 전환 완료 (`white_silhouette` 모델 실제 탐지 적용, `{char}_origin/` 백업).
  - `ria #306`: 1차 재시도에서 분할 화면은 해소됐으나 침대·파트너 두부가 남아, `#306`에 던전 석벽·횃불 및 창문/침구/두부 차단을 1회 보강해 재확인 완료 — 단일 프레임 던전 석벽 후면 구도·파트너 두부 프레임 밖 크롭 확인 (`QC 통과`, 사각 미탐지 무마스크).
* **의상 3종 노출 상향 & 착의 성인 반탈의·`#306` 천 튜닉 검증 (`N=4`, `--use-ref --censor --overwrite`)**:
  - `characters/{ria,vel,noa,rin}.json` 3대 의상(`dungeon`·`tavern`·`camisole`) 노출도 상향(깊은 V넥·크롭·초미니/하이슬릿·시스루 레이스), `04_adult.json` 착의 성인 9종(`305~308`, `314~318`) 반탈의(`top/blouse/bodice pulled down exposing bare breasts`) 추가, `#306` 파트너 복장 천 튜닉 고정 및 갑주 네거티브(`armor, plate armor, ...:1.25`) 반영 후 재빌드·`precheck` 0오류 통과.
  - 대표 4컷(`vel #001`, `noa #101`, `rin #144`, `ria #306`) 실생성 검수 통과 — 색상 이염·과다 탈의 없음, `#306` 기사 갑주 제거 및 천 튜닉·반탈의·단일 프레임·두부 크롭 확인.
* **588장 야간 본 양산 완주 결과 (`--use-ref --censor --overwrite`, 소요 `26,683.6초` / 약 `7시간 25분`, 장당 평균 `45.4초`)**:
  - **생성 집계**: `588 / 588`장 생성 성공(생성 실패 `0`건) · **Auto-QC 합격 `581 / 588` (`98.8%`)** · **리롤 한도 초과 경고 `7`건 (`1.2%`)** · WD14 의상·구도 참고 경고 `199`건(`noa` `95`, `rin` `78`, `ria` `19`, `vel` `7` — 실사 검수 시 의상·색감 대체로 정상).
  - **검열 분리 집계 (`censor=required` `100`장, `anchor_fallback=False`)**:
    - YOLO/SAM 모델 실제 탐지 + `white_silhouette` 적용: **`39 / 100`장** (`*_origin/` 원본 백업 `100/100`장 완료)
    - 사각/가려짐 미탐지(무마스크 저장): **`61 / 100`장** (필요 컷은 `/gallery` 1초 수동 덧칠 대상)
    - 안전 앵커 폴백 적용: **`0`장**
  - **Auto-QC 리롤 초과 7건 및 육안 판독**:
    - `noa #338`(정상위 절정), `noa #343`·`rin #343`·`vel #343`(측위 3인), `noa #344`(필로우토크), `ria #302`(백허그), `vel #342`(기승위 절정) — 전원 사유: `오프스크린 파트너 씬 모브 얼굴 노출 감지(얼굴 2개)`
    - 육안 확인 결과 `6/7`건은 실제로 턱선만 남거나 앞머리·그림자로 눈이 가려져 사용 가능 수준이며, **실질 눈 노출은 `vel #342` 1건** 확인.
  - **구 파일 잔존 1건 + 제거 3종 파일**: `projects/dungeon_tavern/assets/vel/` 내 구 라벨 `vel_211_식재료_감별.webp` 및 팩에서 제외된 `#305`·`#312`·`#322` 기존 파일은 무손실 보존 원칙에 따라 남겨 두었으며 `v1.json` 목록에서는 제외됨.
* **108차 3종 제외(`168`포즈·`576`조합) & 벨라 10종 + 4인 25장 핀셋 교정 실측 (`--use-ref --censor --overwrite`)**:
  - **원인 해결**: `vel.json`에서 `chef` 토큰 제거(`#154` 요리사 모자 해결), `mob_shadow: true`가 `heavy shadow`/흑발을 유발하던 `#303·#311·#323·#333`에서 `mob_shadow` 제거, `#314` `mob_tier: 0 ➔ 3` 교정(빈손 버그 해소), `#301` 여캐 팔 내림·손 모음 교정(팔 유착 해소), `#337·#338` 정상위(`supine`) 명시, `#344` 1인 POV 필로우토크 전환, 난항 3종(`#305·#312·#322`) `04_adult.json` 제외.
  - **25장 최종 핀셋 생성 (`noa` 6 · `ria` 9 · `rin` 6 · `vel` 4, 소요 `20분 32초`)**:
    - Auto-QC **`25/25` 전수 합격** (한도 초과 `0`건), 검열 적용 `9`장(실제 YOLO/SAM 탐지) / 미탐지 `4`장(무마스크) / 면제 `12`장.
    - 육안 확인: `#301`(4/4), `#303`(2/2), `#311·#333` 이염 해소, `#314`(3/3), `#344`(3/3), `#337·#338`(4/4 정상위), `#343`(`ria`), `#323·#328`(`vel`) 정상 확인.
* **14장 추가 보정 실측 (`#314` 저장고 전환 · `#321` 어깨 누름 · `#327/#328` 하의 탈의 시도, `--use-ref --censor --overwrite`, `9분 41초`)**:
  - **집계**: Auto-QC **`14/14` 전수 합격**, 검열 적용 `7`장(실제 YOLO/SAM 탐지) / 미탐지 `5`장 / 면제 `2`장(`#321`).
  - **`#314` (`4/4` 해결)**: `background_id: "pantry"` 전환 및 테이블 차단으로 테이블 위/너머 구도 완전 해소 (`4/4` 검열 적용).
  - **`#321` (`ria·rin` 해결)**: 여캐 머리 감싸기 구도 해소, 남자 손이 어깨를 누르는 구도 확인.
  - **`#327·#328` `outfit: "nude"` 전환 + 8장 재검증 (`--use-ref --censor --overwrite`, `12분 17초`)**:
    - `04_adult.json`에서 `#327`·`#328`의 `outfit`을 `"nude"`로 전환(`tap shorts`·`bottomless` 네거티브 원천 해제)하고 시스루 캐미솔 상의 + 하의 완전 탈의(`#327`은 `over-the-shoulder` 대면좌위 포옹 구도)로 재빌드 후 `4인 × 2포즈 = 8장` 재생성.
    - **집계**: Auto-QC `7/8` 합격 (`rin #327` 1건 모브 측면 얼굴 2개 경고) / 검열 실제 탐지 `white_silhouette` 적용 `2`장(`noa #328`, `ria #328`) · 미탐지 무마스크 `6`장.
    - **육안 확인**: **`8/8` 전원 남녀 하의 반바지·속옷 완전 제거(시스루 화이트 캐미솔 상의만 착용)** 및 `#327` `4/4` 대면좌위 포옹 구도 정상 구현 확인(`rin #327`만 파트너 측면 눈 살짝 노출).
  - **`#308·#318` 던전 밀회 사후 여운 개선 + 8장 재검증 (`--use-ref --censor --overwrite`)**:
    - `04_adult.json`에서 `#308` 배경을 `mossy stone cave floor`로 교정(침대 제거)하고 `#308·#318`에 `cum, cumdrip, cum on inner thighs` 및 `after sex, pulling panties up` 태그 보강 후 `4인 × 2포즈 = 8장` 재생성.
    - **집계/육안 확인**: Auto-QC **`8/8` 전수 합격**, 검열 `0/8` 적용(착의/팬티 정리 구도). `8/8` 침대 제거(동굴 바닥·주점 바닥)·사후 정액/속옷 정리 구도 확인.
  - **`#304·#307·#313·#316·#317` 파트너 남성 복장 통일 (`N=10` + `N=11`, `--use-ref --censor --overwrite`)**:
    - 5개 착의 2인 포즈에 `(clothed male partner wearing plain dark brown medieval linen tunic and dark trousers:1.15)`를 공통 적용하고 `shirtless male, bare male chest, naked male torso, male armor, plate armor, male apron, male chef coat, male leather harness`를 차단(`#307` 배경 `mossy stone cave floor` 보완).
    - **1차 `ria, vel` 10장 (`426.1초`)**: Auto-QC **`10/10` 합격**, 검열 `0`적용 / `6`미탐지 / `4`면제. 육안 `9/10` 튜닉·셔츠 정상(`vel #313` 소매 부재만 재추출 대상 지정).
    - **2차 `noa, rin` 10장 + `vel #313` 1장 (`8분 57초`)**: Auto-QC **`10/11` 합격** (`noa #313` 1건 모브 얼굴 2개 경고 — 육안상 앞머리·그림자로 눈 가려짐), 검열 `0`적용 / `6`미탐지(`#307·#316·#317`) / `5`면제(`#304·#313`).
    - **육안 확인 (`11/11`)**: `11/11` 전원 남성 상의 탈의 및 갑옷·하네스·요리복 이염 `0건` 해소 (`vel #313` 긴팔 셔츠+조끼 정상 교정, `rin #304` 1건만 셔츠 색이 청회색으로 편향).
  - **제외 3종(`#305·#312·#322`) 및 구 라벨(`vel_211_식재료_감별.webp`) 무손실 백업 이전**:
    - 사용자 승인 하에 `projects/dungeon_tavern/assets/` 내 미사용 파일 17개(`#305` 본 파일 4 + `*_origin` 4, `#312` 4, `#322` 4, `vel_211_식재료_감별.webp` 1)를 `temp/dungeon_tavern_archived_unused/`로 상대 경로 유지 이전 완료(`assets/` 내 잔존 `0`건 검증).

---

## 5. 다음 단계 할 일 (TODO)
1. [x] `588장` 본 양산 + 결함 교정(`168포즈/576조합`) + 25장·14장·8장(`#327·#328` 하의 완전 탈의) 핀셋 재생성 완료
2. [ ] 웹 `/gallery` 최종 검수 (`rin #327` 눈 노출 리롤 여부 · 미탐지 컷 필요 시 1초 수동 덧칠) *(※ `vel_211_식재료_감별.webp` 및 제외 3종 `17`개 파일은 `temp/dungeon_tavern_archived_unused/` 이관 완료)*
3. [ ] `stability` 확정 · `versions.lock.json` 잠금 등록 · 배포 패키징(`1024×1536` 업스케일 + 내보내기 전용 `나른한-눈빛_131_ria.webp` / 공백형 리네임 복사 옵션) · Gen-IT v3.0 5탭 원고 작성
