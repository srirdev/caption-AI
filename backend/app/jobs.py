"""In-memory processing jobs with temporary-file cleanup.

Three kinds of job share this machinery: speech transcription (Phase 2),
video analysis for creative text (Phase 4, see analysis.py) and video export
(Phase 5, see render/service.py). Render jobs run on their own worker and keep
their output file after completion until it is downloaded (plus a short grace
period) or expires; every other job deletes its directory when it finishes.

Each job owns a unique temporary directory. The uploaded video is deleted as
soon as audio has been extracted, the audio as soon as transcription ends, and
the directory itself when the job finishes for any reason. A background
sweeper cancels jobs whose client stopped polling, expires old results and
removes orphaned directories left behind by a crash.
"""

import logging
import shutil
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from . import config
from .errors import ProcessingCancelled, ProcessingError

logger = logging.getLogger("captioncraft.jobs")

ACTIVE_STATES = {
    "queued", "extracting_audio", "transcribing", "generating_captions",
    "detecting_scenes", "extracting_frames", "analyzing_frames", "summarizing",
    "preparing_project", "processing_captions", "rendering_overlays", "encoding_video", "finalizing",
}
FINAL_STATES = {"completed", "failed", "cancelled"}
JOB_DIR_PREFIX = "job-"


@dataclass
class Job:
    id: str
    work_dir: Path
    language: str | None
    kind: str = "transcription"  # or "analysis" / "render"
    status: str = "queued"
    detail: str | None = None
    progress: float = 0.0
    created_at: float = field(default_factory=time.time)
    updated_at: float = field(default_factory=time.time)
    last_seen_at: float = field(default_factory=time.time)
    finished_at: float | None = None
    result: dict | None = None
    error: dict | None = None
    cancel_event: threading.Event = field(default_factory=threading.Event)
    request_id: str | None = None  # client idempotency key (render jobs)
    expires_at: float | None = None  # overrides the default result TTL
    downloaded: bool = False
    options: object = None  # TranscriptionOptions for transcription jobs

    def to_dict(self) -> dict:
        data = {
            "job_id": self.id,
            "kind": self.kind,
            "status": self.status,
            "progress": round(self.progress, 3),
            "requested_language": self.language or "auto",
        }
        if self.detail:
            data["detail"] = self.detail
        if self.result is not None:
            data["result"] = self.result
        if self.error is not None:
            data["error"] = self.error
        return data


def _remove(path: Path) -> None:
    try:
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        else:
            path.unlink(missing_ok=True)
    except OSError:
        logger.warning("Could not remove temporary path %s", path.name)


class JobManager:
    def __init__(self) -> None:
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()
        # Transcription is CPU-bound, so jobs run one at a time.
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="caption-job")
        self._render_executor = ThreadPoolExecutor(
            max_workers=max(1, config.RENDER_CONCURRENCY), thread_name_prefix="render-job"
        )
        self._stop = threading.Event()
        self._sweeper: threading.Thread | None = None

    # Lifecycle -----------------------------------------------------------

    def start(self) -> None:
        config.TEMP_ROOT.mkdir(parents=True, exist_ok=True)
        self._remove_orphans(max_age=config.ORPHAN_DIR_SECONDS)
        self._sweeper = threading.Thread(target=self._sweep_loop, name="caption-sweeper", daemon=True)
        self._sweeper.start()

    def shutdown(self) -> None:
        self._stop.set()
        with self._lock:
            jobs = list(self._jobs.values())
        for job in jobs:
            job.cancel_event.set()
        self._executor.shutdown(wait=False, cancel_futures=True)
        self._render_executor.shutdown(wait=False, cancel_futures=True)
        for job in jobs:
            _remove(job.work_dir)

    # Public API ----------------------------------------------------------

    def create(self, language: str | None, kind: str = "transcription") -> Job:
        job_id = uuid.uuid4().hex
        work_dir = config.TEMP_ROOT / f"{JOB_DIR_PREFIX}{job_id}"
        work_dir.mkdir(parents=True, exist_ok=False)
        job = Job(id=job_id, work_dir=work_dir, language=language, kind=kind)
        with self._lock:
            self._jobs[job_id] = job
        return job

    def discard(self, job: Job) -> None:
        """Removes a job that never started (e.g. the upload failed validation)."""
        with self._lock:
            self._jobs.pop(job.id, None)
        _remove(job.work_dir)

    def submit(self, job: Job, video_path: Path, video_duration: float | None) -> None:
        self._executor.submit(self._run, job, video_path, video_duration)

    def submit_task(self, job: Job, task: Callable[[Job], dict]) -> None:
        """Runs `task(job)` with the same lifecycle and cleanup as transcription jobs."""
        executor = self._render_executor if job.kind == "render" else self._executor
        executor.submit(self._run_task, job, task)

    def find_by_request(self, kind: str, request_id: str) -> Job | None:
        """An existing, not-failed job created with this idempotency key (prevents duplicate exports)."""
        with self._lock:
            for job in self._jobs.values():
                if job.kind == kind and job.request_id == request_id and job.status not in ("failed", "cancelled"):
                    job.last_seen_at = time.time()
                    return job
        return None

    def busy_before(self, job: Job) -> bool:
        """True if another job of the same kind is already processing (so this one waits)."""
        with self._lock:
            return any(j is not job and j.kind == job.kind and j.status in ACTIVE_STATES and j.status != "queued"
                       for j in self._jobs.values())

    def output_path(self, job: Job) -> Path | None:
        """The finished export file of a render job, if it still exists."""
        path = job.work_dir / "export.mp4"
        return path if job.kind == "render" and job.status == "completed" and path.is_file() else None

    def mark_downloaded(self, job: Job) -> None:
        """Called after a full download: keep the file only for a short grace period."""
        job.downloaded = True
        grace_until = time.time() + config.RENDER_DOWNLOAD_GRACE_SECONDS
        job.expires_at = min(job.expires_at or grace_until, grace_until)

    def get(self, job_id: str, kind: str | None = None) -> Job | None:
        with self._lock:
            job = self._jobs.get(job_id)
        if job and kind and job.kind != kind:
            return None
        if job:
            job.last_seen_at = time.time()
        return job

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.pop(job_id, None)
        if not job:
            return False
        job.cancel_event.set()
        if job.status in ACTIVE_STATES:
            self._set(job, "cancelled")
        # If the worker is mid-step it also removes the directory when it stops.
        _remove(job.work_dir)
        return True

    def stats(self) -> dict:
        with self._lock:
            jobs = list(self._jobs.values())
        return {
            "active": sum(1 for j in jobs if j.status in ACTIVE_STATES),
            "finished": sum(1 for j in jobs if j.status in FINAL_STATES),
        }

    # Worker --------------------------------------------------------------

    def _set(self, job: Job, status: str, progress: float = 0.0, detail: str | None = None) -> None:
        job.status = status
        job.progress = progress
        job.detail = detail
        job.updated_at = time.time()
        if status in FINAL_STATES:
            job.finished_at = job.updated_at

    def _run(self, job: Job, video_path: Path, video_duration: float | None) -> None:
        from .transcription_service import TranscriptionOptions, run_transcription

        started = time.monotonic()
        try:
            if job.cancel_event.is_set():
                raise ProcessingCancelled()
            options = job.options or TranscriptionOptions()
            job.result = run_transcription(
                job, video_path, video_duration, job.language, options,
                lambda status, progress: self._set(job, status, progress),
            )
            self._set(job, "completed", 1.0)
            logger.info(
                "Job %s completed: %d captions, model=%s, %.1fs audio in %.1fs",
                job.id[:8],
                len(job.result["captions"]),
                job.result["model"],
                job.result["duration"],
                time.monotonic() - started,
            )
        except ProcessingCancelled:
            self._set(job, "cancelled")
            logger.info("Job %s cancelled", job.id[:8])
        except ProcessingError as exc:
            job.error = {"code": exc.code, "message": exc.message}
            self._set(job, "failed")
            logger.info("Job %s failed: %s", job.id[:8], exc.code)
        except Exception:  # noqa: BLE001
            job.error = {
                "code": "transcription_failed",
                "message": "Something went wrong while generating captions. Please try again.",
            }
            self._set(job, "failed")
            logger.exception("Job %s crashed", job.id[:8])
        finally:
            _remove(job.work_dir)

    def _run_task(self, job: Job, task: Callable[[Job], dict]) -> None:
        started = time.monotonic()
        try:
            if job.cancel_event.is_set():
                raise ProcessingCancelled()
            job.result = task(job)
            self._set(job, "completed", 1.0)
            if job.kind == "render":
                job.expires_at = time.time() + config.RENDER_RETENTION_SECONDS
            logger.info("%s job %s completed in %.1fs", job.kind.capitalize(), job.id[:8], time.monotonic() - started)
        except ProcessingCancelled:
            self._set(job, "cancelled")
            logger.info("%s job %s cancelled", job.kind.capitalize(), job.id[:8])
        except ProcessingError as exc:
            job.error = {"code": exc.code, "message": exc.message}
            self._set(job, "failed")
            logger.info("%s job %s failed: %s", job.kind.capitalize(), job.id[:8], exc.code)
        except Exception:  # noqa: BLE001
            job.error = {"code": f"{job.kind}_failed", "message": f"Something went wrong during {job.kind}. Please try again."}
            self._set(job, "failed")
            logger.exception("%s job %s crashed", job.kind.capitalize(), job.id[:8])
        finally:
            # A finished export keeps its directory (only the MP4 remains) until it expires.
            if not (job.kind == "render" and job.status == "completed"):
                _remove(job.work_dir)

    def report(self, job: Job, status: str, progress: float = 0.0, detail: str | None = None) -> None:
        """Progress callback for tasks; also acts as a cancellation checkpoint."""
        if job.cancel_event.is_set():
            raise ProcessingCancelled()
        self._set(job, status, progress, detail)

    # Cleanup -------------------------------------------------------------

    def _sweep_loop(self) -> None:
        while not self._stop.wait(config.SWEEP_INTERVAL_SECONDS):
            try:
                self.sweep()
            except Exception:  # noqa: BLE001
                logger.exception("Sweep failed")

    def sweep(self) -> None:
        now = time.time()
        with self._lock:
            jobs = list(self._jobs.values())

        for job in jobs:
            if job.status in ACTIVE_STATES and now - job.last_seen_at > config.ABANDON_AFTER_SECONDS:
                logger.info("Job %s abandoned by client; cancelling", job.id[:8])
                self.cancel(job.id)
            elif job.finished_at and now > (job.expires_at or job.finished_at + config.RESULT_TTL_SECONDS):
                with self._lock:
                    self._jobs.pop(job.id, None)
                _remove(job.work_dir)

        self._remove_orphans(max_age=config.ORPHAN_DIR_SECONDS)

    def _remove_orphans(self, max_age: float) -> None:
        if not config.TEMP_ROOT.exists():
            return
        with self._lock:
            live = {job.work_dir.name for job in self._jobs.values()}
        now = time.time()
        for path in config.TEMP_ROOT.iterdir():
            if not path.name.startswith(JOB_DIR_PREFIX) or path.name in live:
                continue
            try:
                if now - path.stat().st_mtime > max_age:
                    _remove(path)
            except OSError:
                continue


jobs = JobManager()
