# 🖥️ 플에파(PLEPA) 웹 스튜디오 GUI 운영 & 기능 가이드 (`plepa_gui`)

> 브라우저에서 캐릭터, 포즈, 생성, 갤러리를 다루는 웹 화면(`127.0.0.1:8090`)의 사용법입니다.

---

## 1. 스튜디오 실행 및 전역 구조

```powershell
# PC 로컬 스튜디오 (http://localhost:8090)
..\plepa\.venv\Scripts\python.exe -m plepa_gui.app

# 원격 모바일 터널 + PLEPA_MOBILE_TOKEN 보안 URL 자동 발급 (/mobile?token=...)
..\plepa\.venv\Scripts\python.exe scripts/start_remote.py
```

* **공통 상단 네비게이션바 (`plepa_gui/components/header.py`, `plepa_gui/components/theme.py`)**:
  - **라이트 스튜디오 테마 (`apply_light_studio_theme`)**: 전 페이지에 밝은 중립 스튜디오 팔레트와 CSS 변수 기반 공통 UI 톤을 적용합니다.
  - **로고 (`⚡ PLEPA`)**: 클릭 시 메인 대시보드(`/gallery`) 이동.
  - **8대 메뉴 탭**: `캐릭터 관리` (`/characters`), `포즈 DB` (`/poses`), `배경 프리셋` (`/backgrounds`), `포즈 세트` (`/pose-sets`), `배치 생성` (`/generate`), `갤러리` (`/gallery`), `📱 모바일 뷰어` (`/mobile`), `환경 설정` (`/settings`).
  - **전역 활성 로스터 셀렉터**: 현역 활성 로스터(`campus`, `spy`, `oto` 등 현역 로스터, `status=legacy` 구형 5종 기본 분리)를 전 페이지에 실시간 동기화하며, 앱 초기 기동 시에는 `detect_latest_generated_roster()`로 최근 생성 파일이 존재하는 로스터를 자동 선택합니다.
  - **우측 상태 뱃지**: `🩺 진단`(애니마 포즈·등급·문구 변환·모델 파일을 먼저, 공통 항목을 뒤에 보는 통합 진단), 백그라운드 배치 진행률(`GlobalJobManager` FIFO), ComfyUI(`127.0.0.1:8188`) 연결 감시.

---

## 2. 8대 페이지별 상세 기능

### ① 캐릭터 관리 (`/characters`)
* **무손실 스키마 편집 (`build_updated_character_schema`)**: `sdxl_positive`, `sdxl_nude_positive`, `sdxl_negative`, `signature_accessories`, `outfits`, `profiles`, `pose_restrictions`, `lora` 등을 기존 확장 필드 손실 없이 편집·원자적 저장(`.plepa_backup/` 자동 백업).
* **프롬프트 조립 실시간 미리보기**: 좌측 캐릭터 + 테스트 포즈 선택 시 7단계 Mutator 체인 결과(`Positive / Negative / slot`)를 즉시 확인.
* **그림에 들어가는 문구**: 애니마에서 실제로 쓰이는 칸(`sdxl_positive`)을 앞에 두고, 피할 말을 바로 알려 줍니다. `외형 칸으로 만들기`는 정해진 순서로 문구를 채우고, `최종 문구 보기`는 저장하기 전의 값으로 결과를 보여 줍니다. 애니마에서 쓰지 않는 칸은 접혀 있으며 값은 그대로 저장됩니다. 쓰는 법은 [`캐릭터_조립법.md`](../애니마/캐릭터_조립법.md)에 있고 화면에서도 열립니다.
* **복제 마법사 (`clone_character`)**: 기존 캐릭터의 모든 확장 메타데이터를 보존한 채 새 `prefix`/이름/체형으로 복제.

### ② 포즈 DB 관리 (`/poses`)
* **애니마 포즈 탭**: 묶음, 등급, 장면으로 포즈를 찾고 성공 수, 확인할 곳, 가이드 그림, 최종 문구를 봅니다. `시험 결과 더하기`로 적으면 `grades.json`과 등급표가 함께 바뀝니다. 포즈 내용은 화면에 적힌 파일에서 고치고, 고친 뒤 새로고침하면 보입니다. 고치고 늘리는 법은 [`포즈_제작법.md`](../애니마/포즈_제작법.md)에 있습니다.
* **번호 포즈 탭**: 아래 두 기능은 이 탭에 있습니다.
* **V3 코어 DB (`184`키) & 로스터 이벤트 (`events.json`) 편집**: `000~209` 코드별 `label`, `description`, `required_outfit`, `mob_tier`(`0~3`), `partner_pos`, `mob_shadow`, `status`(`active`/`deprecated`) 조회·수정.
* **라벨 변경 & 에셋 안전 리네임**: 라벨 수정 시 연관 파일 일괄 리네임 드라이런 미리보기 및 2-Pass 적용.

### ③ 배경 프리셋 (`/backgrounds`)
* `projects/{roster}/background.json`의 로스터별 배경 키(`default`, `bedroom`, `aya_tea`, `mai_office` 등)와 `pose_background_mapping.json` 연동 관리.

### ④ 포즈 세트 관리 (`/pose-sets`)
* `data/pose_sets.json`의 V3 표준 세트(`sample10`, `v3_daily_53`, `campus_108`, `oto_108`, `unified_100`, `unified_152` 등 142종 포함) 생성·수정·영숫자 정렬 저장.

### ⑤ 배치 생성 (`/generate`)
* **V3 표준 퀵바 & 옵션 동적 렌더링 (`GENERATION_OPTION_SPECS`)**:
  - **퀵 프리셋**: `sample10`, `v3_daily_53`, `campus_108`, `oto_108`, `unified_152` 등 원클릭 선택.
  - **생성 옵션 (`option_controls.py`)**: 명령줄 옵션과 같은 목록에서 자동으로 만들어집니다. 화면에 있는 옵션은 모두 애니마에서 동작합니다.
  - **`🏅 등급으로 한꺼번에 고르기`**: 시험에서 나온 등급(A~C)을 고르면 그 등급의 1인 또는 2~3인 포즈가 모두 들어갑니다. 실행 한 번에 포즈마다 1장이므로 B와 C는 여러 번 뽑습니다.
  - **`👥 2~3인 포즈 고르기`**: `P` 포즈를 여러 개 고르면 코드 직접 입력 칸에 들어갑니다. ⚠️는 결과 확인이 필요한 포즈, ❔는 확인 전입니다. 함께 나올 캐릭터는 페어 칸에 쉼표로 2명까지 적고, 비우면 남자 자리에 기본 상대역이 들어갑니다. 팩 작품에서는 쓰지 않습니다.
  - **`🎭 범용 포즈 고르기`**: 여러 장면에 돌려 쓰는 1인 `U` 포즈를 고릅니다. `전체`를 누르면 모두 선택합니다. 2~3인 포즈와 함께 고르면 코드가 합쳐집니다.
  - **`🗺️ 세계관`**: 세계관을 고르면 옆 상자에 전용 포즈(★)와 그 세계관 배경으로 옮긴 범용 포즈가 나옵니다. 세계관을 바꾸면 고른 세계관 포즈는 비워집니다. 늘리는 법은 [`세계관_포즈_가이드.md`](../애니마/세계관_포즈_가이드.md)에 있습니다.
* **2~3인 그림 다시 뽑기**: 원래 파일 이름의 `_with_상대`를 읽어 같은 상대로 뽑습니다. 이름에 상대가 없으면 기본 상대역(`mob`)으로 뽑고, 3인 포즈처럼 상대가 꼭 필요하면 `상대 캐릭터를 입력하세요`라고 알립니다.
* **팩 작품의 누락 채우기**: 팩 포즈와 확정 2~3인 포즈만 셉니다. 확정은 그 작품에서 한 캐릭터라도 이미 만들었고 `poses.json`의 상태가 `ok`인 포즈입니다. `_legacy`와 `*_origin` 폴더는 갤러리, 누락 계산, 다시 뽑기에서 모두 뺍니다.
* **검열 기본값**: 새로 뽑기, 다시 뽑기, 누락 채우기는 검열 없이 만듭니다. 검열은 나중에 따로 돌립니다. 검열 대상 포즈를 새로 만들면 무검열본을 `_origin`에도 넣어 `재검열` 버튼을 바로 쓸 수 있습니다. 옛 `_origin` 그림은 지우지 않고 `assets/_legacy/<날짜>/`로 옮깁니다.
* **FIFO 대기열 일원화**: `/generate` 및 `/gallery`의 누락 채우기·리롤 요청은 모두 `GlobalJobManager.enqueue_job()` FIFO 대기열을 통해 ComfyUI 경합 없이 순차 실행됩니다.

### ⑥ 에셋 갤러리 & 통합 작업실 (`/gallery`)
* **모듈 아키텍처 (`gallery.py` + `gallery_parts/` + `plepa_gui/thumb_cache.py`)**: `cache`, `filter_logic`, `gallery_persist`, `html_grid`, `pose_picker`, `data_helpers`, `dialogs`, `queue_panel`, `controls`, `views`, `lightbox`, `lightbox_actions`로 책임 분리되어 모든 모듈이 단일 책임 구조를 유지합니다.
* **경량 HTML 매트릭스 & `/api/thumb` 디스크 썸네일 캐시**:
  - 매트릭스·단일 그리드는 `html_grid`의 단일 `ui.html()` 테이블(`loading="lazy"`, `content-visibility: auto`, 부모 이벤트 위임)로 대용량 에셋을 DOM 부하 없이 렌더링하며, `GET /api/thumb`(`plepa_gui/thumb_cache.py`)가 280px WebP 썸네일을 `temp/thumb_cache/`에 캐싱해 초기 로딩 지연을 제거합니다.
  - 로스터 단위 파일 인덱스는 `cache`의 메모리 스냅샷으로 재스캔을 줄이고, 파일 변경(생성/삭제/리터치/리롤) 시 즉시 무효화합니다.
* **하이브리드 탐색·필터 & `localStorage` 영속성**:
  - 섹션 칩(`전체`/`일상`/`친밀` 등)·키워드/포즈코드 검색(`020,024` 쉼표 다중 검색 포함)·`포즈 피커`(`pose_picker` 멀티 선택 + 로스터별 커스텀 프리셋 저장)·`📌 핀` 고정·페이지네이션(`12/16/24`)·썸네일 크기 토글(`작게 sm`/`보통 md`/`크게 lg`, `object-fit: contain` 가로/세로 무왜곡)·최신 생성순/포즈순(`NEW` 뱃지)·성별·미생성 필터를 제공하며 `gallery_persist`가 브라우저 `localStorage`에 상태를 자동 저장·복원합니다.
* **2D 키보드 라이트박스 & 패키징**:
  - 라이트박스(`lightbox`)에서 `←/→/↑/↓` 2D 방향키로 캐릭터·포즈 셀을 직접 이동하며 확대 검수하고, `📦 Genit 내보내기` (`GenitExporter.export_roster()` — 로컬 원본 100% 보존 + 패키지용 `1024×1536` Lanczos 중앙 크롭 통일)를 지원합니다.
* **인라인 3대 액션**:
  - `✏️ 직접 고치기`: 붓으로 칠하거나 지우개로 고치기 전 그림을 되살립니다. 처음 고칠 때 원래 그림을 `_origin` 폴더에 한 번 보관합니다.
  - `🔄 원본 복원` · `🎲 리롤` · `휴지통`(되돌리기 가능).

### ⑦ 모바일 전용 고속 뷰어 (`/mobile` · `/m`)
* Vue/Quasar 오버헤드 없는 경량 HTML5 스와이프 뷰어(`pages/mobile_viewer.py` 파사드 + `static/mobile_viewer.{css,html,js}`) + `retouch_editor.py` 직접 고치기 + 원격 구동 시 `PLEPA_MOBILE_TOKEN` 쿠키·Origin 인증(`api_security.py`, `api_file_ops.py`) 자동 적용.
* 보조 벤치마크 경로: `/otoko` (`/o`), `/compare` (`/c`), `/view_image`.

### ⑧ 환경 설정 (`/settings`)
* **생성 기본값**: ComfyUI 주소, 기본 작품, 애니마 체크포인트, 스텝, CFG, 샘플러, 크기. `data/config.json`에 저장됩니다. 예전 파일에 남은 SDXL 값은 읽지 않습니다.
* 작품마다 다른 값은 `projects/{작품}/generation.json`의 `anima_*`에 적으며 전역 설정보다 우선합니다.
