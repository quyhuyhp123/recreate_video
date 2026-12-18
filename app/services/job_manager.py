from __future__ import annotations

import asyncio
import json
import os
import shutil
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from app.config import JOBS_FILE, OUTPUTS_DIR, settings
from app.models import JobRecord, JobStatus, RuntimeCredentials
from app.services.pipeline import JobCancelled, execute_dance_pipeline


TERMINAL_STATUSES = (JobStatus.COMPLETED, JobStatus.FAILED)
SAVE_INTERVAL_SEC = 1.0


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class JobManager:
    """Quản lý job: lưu jobs.json an toàn đa luồng, xếp hàng thật, hủy job khi xóa.

    `update_job` được gọi cả từ event loop lẫn từ các worker thread (asyncio.to_thread),
    nên mọi truy cập vào `_jobs` và file jobs.json đều đi qua `_lock`.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._jobs: dict[str, JobRecord] = {}
        self._tasks: dict[str, asyncio.Task] = {}
        self._cancelled: set[str] = set()
        self._last_save = 0.0
        self._semaphores: dict[int, asyncio.Semaphore] = {}
        self._load_jobs()

    # ------------------------------------------------------------------ persistence
    def _load_jobs(self) -> None:
        if not JOBS_FILE.exists():
            return
        try:
            raw = json.loads(JOBS_FILE.read_text(encoding="utf-8"))
        except Exception:
            # Không âm thầm xóa lịch sử: giữ lại file hỏng để người dùng tự kiểm tra
            backup = JOBS_FILE.with_name(f"jobs.corrupt-{int(time.time())}.json")
            JOBS_FILE.replace(backup)
            return

        recovered = False
        for item in raw:
            try:
                rec = JobRecord.model_validate(item)
            except Exception:
                continue
            if rec.status not in TERMINAL_STATUSES:
                # Server đã tắt khi job đang chạy → task không còn, đánh dấu thất bại thay vì treo mãi
                rec.status = JobStatus.FAILED
                rec.error = "Server đã khởi động lại khi tác vụ đang xử lý. Vui lòng chạy lại tác vụ."
                rec.step_message = f"Thất bại: {rec.error}"
                rec.logs.append(f"LỖI: {rec.error}")
                recovered = True
            self._jobs[rec.id] = rec
        if recovered:
            self._save_jobs(force=True)

    def _save_jobs(self, force: bool = False) -> None:
        with self._lock:
            now = time.monotonic()
            if not force and now - self._last_save < SAVE_INTERVAL_SEC:
                return
            self._last_save = now
            ordered = sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)
            payload = [j.model_dump(mode="json") for j in ordered[:100]]
            JOBS_FILE.parent.mkdir(parents=True, exist_ok=True)
            tmp = JOBS_FILE.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
            tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(tmp, JOBS_FILE)  # ghi nguyên tử: không bao giờ để lại file JSON dở dang

    # ------------------------------------------------------------------ queries
    def list_jobs(self) -> list[JobRecord]:
        with self._lock:
            return sorted(self._jobs.values(), key=lambda j: j.created_at, reverse=True)

    def get_job(self, job_id: str) -> Optional[JobRecord]:
        with self._lock:
            return self._jobs.get(job_id)

    def update_job(self, job: JobRecord) -> None:
        with self._lock:
            if job.id in self._cancelled or job.id not in self._jobs:
                # Job đã bị xóa: dừng worker thread ở lần log kế tiếp, KHÔNG thêm lại vào lịch sử
                raise JobCancelled(job.id)
            job.updated_at = _now_iso()
            self._jobs[job.id] = job
            self._save_jobs(force=job.status in TERMINAL_STATUSES)

    # ------------------------------------------------------------------ execution
    def _get_semaphore(self) -> asyncio.Semaphore:
        # Mỗi event loop một semaphore (TestClient / reload có thể tạo loop mới)
        loop = asyncio.get_running_loop()
        sem = self._semaphores.get(id(loop))
        if sem is None:
            sem = asyncio.Semaphore(max(1, settings.max_concurrent_jobs))
            self._semaphores = {id(loop): sem}
        return sem

    def create_and_start(
        self,
        job: JobRecord,
        job_dir: Path,
        person_raw_path: Optional[Path],
        garment_raw_path: Optional[Path],
        driving_video_raw_path: Optional[Path],
        creds: RuntimeCredentials,
    ) -> JobRecord:
        with self._lock:
            self._jobs[job.id] = job
            self._save_jobs(force=True)

        async def _runner() -> None:
            sem = self._get_semaphore()
            if sem.locked():
                job.step_message = "Đang chờ tới lượt — các tác vụ trước vẫn đang xử lý..."
                job.logs.append(job.step_message)
            try:
                async with sem:
                    if job.id in self._cancelled:
                        return
                    await execute_dance_pipeline(
                        job=job,
                        job_dir=job_dir,
                        person_raw_path=person_raw_path,
                        garment_raw_path=garment_raw_path,
                        driving_video_raw_path=driving_video_raw_path,
                        creds=creds,
                        on_update=self.update_job,
                    )
            except (JobCancelled, asyncio.CancelledError):
                pass
            finally:
                with self._lock:
                    self._tasks.pop(job.id, None)
                    cancelled = job.id in self._cancelled
                if cancelled and job_dir.exists():
                    # Worker thread có thể đã ghi thêm file sau lần xóa đầu tiên
                    shutil.rmtree(job_dir, ignore_errors=True)

        task = asyncio.create_task(_runner())
        with self._lock:
            self._tasks[job.id] = task
        return job

    def delete_job(self, job_id: str) -> bool:
        with self._lock:
            if job_id not in self._jobs:
                return False
            self._cancelled.add(job_id)
            task = self._tasks.get(job_id)
            self._jobs.pop(job_id, None)
            self._save_jobs(force=True)
        if task and not task.done():
            task.cancel()
        job_dir = OUTPUTS_DIR / job_id
        if job_dir.exists():
            shutil.rmtree(job_dir, ignore_errors=True)
        return True


job_manager = JobManager()
