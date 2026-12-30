# 휴대폰으로 그림 보고 고치기

집 밖이나 휴대폰에서 그림을 보고, 직접 고치고, 다시 뽑는 방법입니다.

## 1. 켜기

```powershell
..\plepa\.venv\Scripts\python.exe scripts/start_remote.py
```

1. 화면 서버(8090)가 꺼져 있으면 토큰을 새로 만들어 켭니다. 토큰 없이 이미 열려 있는 서버는 밖으로 내보내지 않습니다.
2. `cloudflared.exe`로 임시 주소를 열고 `/mobile?token=...` 링크를 출력합니다.
3. 링크를 휴대폰에서 엽니다. 토큰은 비밀번호와 같으니 다른 사람에게 보내지 않습니다.

AI가 사용자에게 주소를 줄 때는 누를 수 있는 링크로 줍니다.

## 2. 할 수 있는 일

| 단추 | 하는 일 |
|---|---|
| 직접 고치기 | 붓으로 칠하거나 지우개로 고치기 전 그림을 되살림. 붓 크기 6~80 |
| 원본 복원 | 직접 고치기 전 그림으로 되돌림 |
| 다시 뽑기 | 대기열에 넣어 순서대로 다시 뽑음 |
| 빠진 그림 채우기 | 아직 없는 포즈를 대기열에 넣음 |
| 휴지통 | 지우고, 바로 되돌릴 수 있음 |

- 처음 고칠 때 원래 그림을 `{캐릭터}_origin/`에 한 번만 보관합니다. 여러 번 고쳐도 첫 그림으로 돌아갑니다.
- 다시 뽑으면 새 그림이 기준이 되므로 보관해 둔 옛 원본은 지웁니다.
- 원본 폴더에 직접 덮어쓰는 요청은 서버가 막습니다.

## 3. 코드 위치

| 부분 | 파일 |
|---|---|
| 휴대폰 화면 | `plepa_gui/pages/mobile_viewer.py`, `plepa_gui/static/mobile_viewer.{css,html,js}` |
| 직접 고치기 | `plepa_gui/components/retouch_editor.py`, `plepa_gui/static/retouch_editor.{css,html,js}` |
| 고치기·복원 처리 | `plepa_gui/api_file_ops.py` |
| 토큰 확인 | `plepa_gui/api_security.py`, `plepa_gui/token_middleware.py`, `plepa_gui/lan_access.py` |

## 4. 안 될 때

| 증상 | 할 일 |
|---|---|
| 401, 403 오류 | `start_remote.py`가 출력한 링크 전체로 다시 엽니다 |
| 포트가 이미 쓰임 | [`RUNBOOK.md`](RUNBOOK.md) 3절의 명령으로 8090을 비웁니다 |
| 주소가 열리지 않음 | `$env:TEMP\plepa_tunnel.log`를 봅니다. 임시 주소는 켤 때마다 바뀝니다 |
