"""
plepa_engine.services.job_resume
배치 작업의 이어 하기 상태: 대기열 디스크 저장, 연속 실패 시 일시정지, 남은 작업 다시 등록.

GUI를 끄거나 ComfyUI가 멈춰도 남은 작업을 잃지 않게 한다. 남은 작업은 자동으로 시작하지 않고
사용자가 "이어 하기"를 눌러야 다시 등록된다.
"""

from __future__ import annotations

from dataclasses import asdict, fields
import json
import logging
from pathlib import Path
import time
from typing import Any, Dict, List, Optional
import uuid

from plepa_engine.config import ROOT_DIR
from plepa_engine.services.generation_service import GenerationParams

logger = logging.getLogger(__name__)

JOB_STATE_FILE = ROOT_DIR / ".plepa_state" / "job_queue.json"
OFFLINE_FAIL_LIMIT = 3  # 이만큼 연속 실패했고 ComfyUI도 응답하지 않으면 멈춘다
ANY_FAIL_LIMIT = 8  # ComfyUI가 응답해도 이만큼 연속 실패하면(메모리 부족 등) 멈춘다


def comfy_reachable() -> bool:
    """현재 설정된 ComfyUI 서버가 응답하는지 확인한다."""
    from plepa_engine.comfy_client import ComfyClient
    from plepa_engine.services.config_service import default_config_service

    try:
        return bool(ComfyClient(host=default_config_service.get_config().get("comfy_host")).check_connection())
    except Exception:  # noqa: BLE001 - 확인 자체가 실패하면 꺼진 것으로 본다
        return False


def make_entry(params: GenerationParams, label: str, started_at: Optional[float]) -> Dict[str, Any]:
    return {"params": asdict(params), "label": label, "started_at": started_at}


def entry_to_params(entry: Dict[str, Any]) -> GenerationParams:
    """저장된 작업을 파라미터로 되돌린다. 덮어쓰기 작업은 이미 새로 만든 파일을 다시 만들지 않게 시각을 넘긴다."""
    known = {f.name for f in fields(GenerationParams)}
    params = GenerationParams(**{k: v for k, v in entry["params"].items() if k in known})
    if params.overwrite and params.overwrite_since is None and entry.get("started_at"):
        params.overwrite_since = float(entry["started_at"])
    return params


def load_entries(path: Path) -> List[Dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8")).get("jobs", [])
        valid = []
        for entry in raw:
            entry_to_params(entry)  # 읽을 수 없는 항목은 아래에서 걸러진다
            valid.append(entry)
        return valid
    except Exception as exc:  # noqa: BLE001 - 손상된 기록 때문에 GUI가 안 켜지면 안 된다
        logger.warning("남은 작업 기록을 읽지 못했습니다 (%s): %s", path, exc)
        return []


def save_entries(path: Path, entries: List[Dict[str, Any]]) -> None:
    tmp = path.with_name(f"{path.stem}_{uuid.uuid4().hex[:6]}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps({"saved_at": time.time(), "jobs": entries}, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
    except OSError as exc:
        tmp.unlink(missing_ok=True)
        logger.warning("남은 작업 기록을 저장하지 못했습니다 (%s): %s", path, exc)


class ResumableJobsMixin:
    """GlobalJobManager에 저장·일시정지·이어 하기를 더한다. `_lock`, `_queue`, `_active_job_record`를 함께 쓴다."""

    def _init_resume_state(self) -> None:
        self._state_path: Optional[Path] = None  # enable_persistence() 전에는 디스크에 쓰지 않는다
        self._resumable: List[Dict[str, Any]] = []
        self.pause_requested: bool = False
        self.pause_reason: str = ""
        self._fail_streak: int = 0

    def enable_persistence(self, path: Path = JOB_STATE_FILE) -> int:
        """디스크 저장을 켜고 지난 실행에서 남은 작업을 불러온다. 반환: 남은 작업 수."""
        with self._lock:
            self._state_path = path
            self._resumable = load_entries(path)
            if self._resumable and not self.pause_reason:
                self.pause_reason = "지난번에 끝나지 않은 작업이 있습니다."
            return len(self._resumable)

    def _pending_entries_locked(self) -> List[Dict[str, Any]]:
        """아직 끝나지 않은 작업(실행 중 + 대기)을 저장용 목록으로 만든다."""
        out: List[Dict[str, Any]] = []
        rec = self._active_job_record
        if self.active_params is not None and rec is not None and not self.cancel_requested:
            out.append(make_entry(self.active_params, rec["label"], rec.get("started_epoch")))
        out.extend(make_entry(item[0], item[3]["label"], None) for item in self._queue)
        return [e for e in out if not (e["params"].get("dry_run") or e["params"].get("mock"))]

    def _persist_locked(self) -> None:
        if self._state_path is not None:
            save_entries(self._state_path, self._resumable + self._pending_entries_locked())

    def _track_failure(self, success: bool, skipped: bool, error: str) -> None:
        """연속 실패를 세어 한도를 넘으면 일시정지를 요청한다."""
        if success:
            if not skipped:
                self._fail_streak = 0
            return
        self._fail_streak += 1
        if self.pause_requested or self._fail_streak < OFFLINE_FAIL_LIMIT:
            return
        if not comfy_reachable():
            self._request_pause(f"ComfyUI가 응답하지 않아 멈췄습니다 (연속 {self._fail_streak}장 실패).")
        elif self._fail_streak >= ANY_FAIL_LIMIT:
            self._request_pause(f"연속 {self._fail_streak}장 실패해 멈췄습니다. 마지막 오류: {error or '알 수 없음'}")

    def _request_pause(self, reason: str) -> None:
        with self._lock:
            self.pause_requested, self.pause_reason = True, reason

    def _move_to_resumable_locked(self) -> None:
        """실행 중이던 작업과 대기열을 "이어 할 작업"으로 옮기고 대기열을 비운다."""
        self._resumable = self._pending_entries_locked() + self._resumable
        now = time.strftime("%H:%M:%S")
        if self._active_job_record is not None:
            self._active_job_record.update({"status": "paused", "error": self.pause_reason})
        while self._queue:
            item = self._queue.popleft()
            item[3].update({"status": "paused", "finished_at": now})
            if item[2] is not None:
                try:
                    item[2]([], InterruptedError(self.pause_reason))
                except Exception:  # noqa: BLE001 - 화면 콜백 오류가 일시정지를 막으면 안 된다
                    logger.debug("일시정지 콜백 오류", exc_info=True)

    def resume_jobs(self) -> int:
        """남은 작업을 순서대로 다시 등록한다. 이미 만든 이미지는 생성 단계에서 건너뛴다. 반환: 등록 수."""
        with self._lock:
            entries, self._resumable = self._resumable, []
            self.pause_reason = ""
        for entry in entries:
            self.enqueue_job(entry_to_params(entry), label=entry.get("label") or "")
        return len(entries)

    def discard_resumable(self) -> int:
        """남은 작업을 버린다(이미 만든 이미지는 그대로 둔다)."""
        with self._lock:
            count, self._resumable, self.pause_reason = len(self._resumable), [], ""
            self._persist_locked()
            return count
