"""CaptionCraft AI backend – speech-to-text captions and AI creative text.

Endpoints
  GET    /api/health                  service + model status
  GET    /api/languages               supported languages
  POST   /api/transcribe              upload a video, start a caption job (202)
  GET    /api/transcribe/{job_id}     poll job status; includes captions when done
  DELETE /api/transcribe/{job_id}     cancel a job and delete its temporary files
  GET    /api/transcription/options   Whisper models the UI may offer

  GET    /api/ai/status               creative-text AI model configuration/reachability
  POST   /api/video/analyze           upload a video, start a scene/frame analysis job (202)
  GET    /api/video/analyze/{job_id}  poll analysis status; includes the analysis when done
  DELETE /api/video/analyze/{job_id}  cancel an analysis and delete its temporary files
  POST   /api/video/generate-text     generate creative text suggestions from an analysis

  POST   /api/render                  upload video + render spec + settings, start an export (202)
  GET    /api/render/{job_id}         poll export status/progress; includes file info when done
  GET    /api/render/{job_id}/download   the finished MP4 (?inline=1 for in-page preview)
  DELETE /api/render/{job_id}         cancel an export or delete its file
"""

import json
import logging
import re
import threading
import time
import unicodedata
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Body, FastAPI, File, Form, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.background import BackgroundTask

from . import ai_client, config
from .analysis import analyze_video, normalize_transcript
from .creative import generate_text
from .errors import ProcessingError
from .jobs import jobs
from .languages import AUTO, MIXED_MODES, SUPPORTED_LANGUAGES, normalize_language
from .media import ffmpeg_available, looks_like_video
from .render.fonts import fonts_available
from .render.service import render_video
from .transcription_service import TranscriptionOptions, engine_status
from .transcriber import transcriber

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpx2").setLevel(logging.WARNING)
logger = logging.getLogger("captioncraft")

CHUNK_SIZE = 1024 * 1024
# Allowance for multipart boundaries and form fields on top of the file itself.
MULTIPART_OVERHEAD = 1024 * 1024


@asynccontextmanager
async def lifespan(_app: FastAPI):
    jobs.start()
    if config.PRELOAD_MODEL:
        threading.Thread(target=_preload_model, name="model-preload", daemon=True).start()
    yield
    jobs.shutdown()


def _preload_model() -> None:
    try:
        transcriber.load()
    except ProcessingError:
        pass  # Status and error are exposed via /api/health.


app = FastAPI(title="CaptionCraft AI API", version="0.5.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["*"],
)


@app.exception_handler(ProcessingError)
async def processing_error_handler(_request: Request, exc: ProcessingError):
    return JSONResponse(
        status_code=exc.status_code, content={"error": {"code": exc.code, "message": exc.message}}
    )


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "model": {
            "name": transcriber.model_name or config.WHISPER_MODEL,
            "status": transcriber.status,
            "device": transcriber.device,
            "error": transcriber.error,
        },
        "ffmpeg": ffmpeg_available(),
        "ai": {"configured": ai_client.is_configured()},
        "render": {"fonts": fonts_available(), "max_seconds": config.MAX_RENDER_SECONDS},
        "jobs": jobs.stats(),
        "max_upload_bytes": config.MAX_UPLOAD_BYTES,
    }


@app.get("/api/languages")
def languages():
    return {
        "default": AUTO,
        "languages": [{"code": code, **info} for code, info in SUPPORTED_LANGUAGES.items()],
    }


@app.post("/api/transcribe", status_code=202)
async def create_transcription(
    request: Request,
    file: UploadFile = File(...),
    language: str = Form(AUTO),
    duration: float | None = Form(None),
    model: str | None = Form(None),
    vad: str | None = Form(None),
    word_timestamps: str | None = Form(None),
    enhance: str | None = Form(None),
    keywords: str | None = Form(None),
    profile: str = Form("auto"),
    conversational: bool = Form(True),
    correction: bool = Form(False),
    separate_music: bool = Form(False),
    spellings: str = Form(""),
    reviewed: bool = Form(True),
    inspector: bool = Form(True),
):
    content_length = int(request.headers.get("content-length") or 0)
    if content_length > config.MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD:
        raise _too_large()

    language_code = _language(language)
    options = TranscriptionOptions.parse(model, vad, word_timestamps, enhance, keywords,
                                         profile, conversational, correction, separate_music, spellings, reviewed, inspector)

    extension = _check_extension(file, audio=True)
    duration = _check_duration(duration)

    job = jobs.create(language_code)
    job.options = options
    video_path = await _receive_video(job, file, extension)
    logger.info(
        "Job %s queued: %.1f MB, model=%s, language=%s",
        job.id[:8],
        video_path.stat().st_size / 1024 / 1024,
        options.model,
        language_code or AUTO,
    )
    jobs.submit(job, video_path, duration)
    return job.to_dict()


def _language(value: str) -> str | None:
    try:
        return normalize_language(value)
    except ValueError:
        raise ProcessingError(
            "invalid_language",
            f"Unsupported language '{value}'. Use 'auto', {', '.join(map(repr, MIXED_MODES))} or one of: {', '.join(SUPPORTED_LANGUAGES)}.",
        )


AUDIO_EXTENSIONS = {".mp3", ".wav", ".flac", ".m4a"}


def _check_extension(file: UploadFile, audio=False) -> str:
    extension = Path(file.filename or "").suffix.lower()
    if audio and extension in AUDIO_EXTENSIONS:
        return extension
    if extension not in config.ALLOWED_EXTENSIONS:
        raise ProcessingError(
            "unsupported_file", "Unsupported file type. Please upload an MP4, MOV or WEBM video.", 415
        )
    return extension


def _check_duration(duration: float | None) -> float | None:
    return duration if duration is not None and 0 < duration < 24 * 3600 else None


async def _receive_video(job, file: UploadFile, extension: str) -> Path:
    """Streams the upload into the job's temp dir; discards the job on any failure."""
    video_path = job.work_dir / f"video{extension}"
    try:
        written = await _save_upload(file, video_path)
        if written == 0:
            raise ProcessingError("empty_file", "The uploaded file is empty.")
    except BaseException:
        # Includes client disconnects mid-upload.
        jobs.discard(job)
        raise
    finally:
        await file.close()
    return video_path


async def _save_upload(upload: UploadFile, destination: Path) -> int:
    written = 0
    with destination.open("wb") as out:
        while chunk := await upload.read(CHUNK_SIZE):
            if written == 0 and not valid_header(destination.suffix, chunk[:16]):
                raise ProcessingError(
                    "invalid_video", "The media header does not match a supported recording format.", 415
                )
            written += len(chunk)
            if written > config.MAX_UPLOAD_BYTES:
                raise _too_large()
            out.write(chunk)
    return written


def valid_header(extension, head):
    if extension == ".flac":
        return head.startswith(b"fLaC")
    if extension == ".wav":
        return head.startswith(b"RIFF") and head[8:12] == b"WAVE"
    if extension == ".mp3":
        return head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 255 and head[1] & 224 == 224)
    return looks_like_video(head)


def _too_large() -> ProcessingError:
    limit_mb = config.MAX_UPLOAD_BYTES // (1024 * 1024)
    return ProcessingError("file_too_large", f"The video is larger than the {limit_mb} MB limit.", 413)


@app.get("/api/transcribe/{job_id}")
def get_transcription(job_id: str):
    job = jobs.get(job_id, "transcription")
    if not job:
        raise ProcessingError("job_not_found", "This captioning job does not exist or has expired.", 404)
    return job.to_dict()


@app.delete("/api/transcribe/{job_id}", status_code=204)
def delete_transcription(job_id: str):
    jobs.cancel(job_id)
    return Response(status_code=204)


# ---- Phase 4: AI creative text ------------------------------------------------


@app.get("/api/ai/status")
def ai_status():
    return ai_client.ai_status()


@app.post("/api/video/analyze", status_code=202)
async def create_analysis(
    request: Request,
    file: UploadFile = File(...),
    duration: float | None = Form(None),
    transcript: str | None = Form(None),
):
    """Starts an analysis job. Scene detection and frame extraction always run
    (FFmpeg); AI frame descriptions and the summary run only when a model is
    configured – the result says which via `ai_used`."""
    content_length = int(request.headers.get("content-length") or 0)
    if content_length > config.MAX_UPLOAD_BYTES + MULTIPART_OVERHEAD:
        raise _too_large()
    extension = _check_extension(file)
    duration = _check_duration(duration)
    try:
        transcript_lines = normalize_transcript(json.loads(transcript)) if transcript else []
    except json.JSONDecodeError:
        raise ProcessingError("invalid_transcript", "The transcript must be a JSON list of caption lines.")

    job = jobs.create(None, kind="analysis")
    video_path = await _receive_video(job, file, extension)
    logger.info("Analysis job %s queued (%d transcript lines, ai=%s)", job.id[:8], len(transcript_lines),
                ai_client.is_configured())

    def task(running_job):
        return analyze_video(
            running_job.work_dir,
            video_path,
            duration,
            transcript_lines,
            running_job.cancel_event,
            lambda status, progress, detail: jobs.report(running_job, status, progress, detail),
        )

    jobs.submit_task(job, task)
    return job.to_dict()


@app.get("/api/video/analyze/{job_id}")
def get_analysis(job_id: str):
    job = jobs.get(job_id, "analysis")
    if not job:
        raise ProcessingError("job_not_found", "This analysis job does not exist or has expired.", 404)
    return job.to_dict()


@app.delete("/api/video/analyze/{job_id}", status_code=204)
def delete_analysis(job_id: str):
    jobs.cancel(job_id)
    return Response(status_code=204)


@app.post("/api/video/generate-text")
def create_text_suggestions(body: dict = Body(...)):
    """Synchronous: returns {"suggestions": [...]} or a clear error (e.g. ai_not_configured)."""
    return generate_text(body)


# ---- Phase 5: video export ----------------------------------------------------

MAX_SPEC_BYTES = 25 * 1024 * 1024
REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")


def _safe_stem(filename: str | None) -> str:
    """A download-safe base name derived from the original file name (letters/digits only)."""
    stem = Path(filename or "video").stem
    stem = unicodedata.normalize("NFKC", stem)
    stem = re.sub(r"[^\w\-]+", "-", stem, flags=re.UNICODE).strip("-_")
    return (stem or "video")[:60]


def _render_job_dict(job) -> dict:
    data = job.to_dict()
    if job.status == "queued":
        data["detail"] = "Waiting for another export to finish" if jobs.busy_before(job) else "Starting the renderer"
    data["download_available"] = jobs.output_path(job) is not None
    data["downloaded"] = job.downloaded
    if job.expires_at:
        data["expires_in"] = max(0, int(job.expires_at - time.time()))
    return data


@app.post("/api/render", status_code=202)
async def create_render(
    request: Request,
    file: UploadFile = File(...),
    spec: UploadFile = File(...),
    settings: str = Form(...),
    request_id: str = Form(...),
):
    if not REQUEST_ID_RE.match(request_id):
        raise ProcessingError("invalid_request", "A valid export request id is required.")
    existing = jobs.find_by_request("render", request_id)
    if existing:  # Same export submitted twice (double click, retry): reuse the job.
        await file.close()
        await spec.close()
        return JSONResponse(_render_job_dict(existing), status_code=200)

    content_length = int(request.headers.get("content-length") or 0)
    if content_length > config.MAX_UPLOAD_BYTES + MAX_SPEC_BYTES + MULTIPART_OVERHEAD:
        raise _too_large()
    extension = _check_extension(file)
    try:
        raw_settings = json.loads(settings)
        raw_spec_bytes = await spec.read(MAX_SPEC_BYTES + 1)
        if len(raw_spec_bytes) > MAX_SPEC_BYTES:
            raise ProcessingError("invalid_render_spec", "The project is too large to export.", 413)
        raw_spec = json.loads(raw_spec_bytes.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        raise ProcessingError("invalid_render_spec", "The export settings or project data are not valid JSON.")
    finally:
        await spec.close()

    job = jobs.create(None, kind="render")
    job.request_id = request_id
    stem = _safe_stem(file.filename)
    video_path = await _receive_video(job, file, extension)
    logger.info("Render job %s queued (%.1f MB)", job.id[:8], video_path.stat().st_size / 1024 / 1024)

    def task(running_job):
        return render_video(
            running_job.work_dir, video_path, raw_spec, raw_settings, stem, running_job.cancel_event,
            lambda status, progress, detail: jobs.report(running_job, status, progress, detail),
        )

    jobs.submit_task(job, task)
    return _render_job_dict(job)


@app.get("/api/render/{job_id}")
def get_render(job_id: str):
    job = jobs.get(job_id, "render")
    if not job:
        raise ProcessingError("job_not_found", "This export does not exist or has expired.", 404)
    return _render_job_dict(job)


@app.get("/api/render/{job_id}/download")
def download_render(job_id: str, request: Request, inline: bool = False):
    job = jobs.get(job_id, "render")
    if not job:
        raise ProcessingError("job_not_found", "This export does not exist or has expired.", 404)
    if job.status != "completed":
        raise ProcessingError("not_ready", "The export has not finished yet.", 409)
    path = jobs.output_path(job)
    if not path:
        raise ProcessingError("file_expired", "The exported file has been deleted. Please export again.", 410)
    # Only a complete (non-range) attachment download starts the short deletion grace period.
    full_download = not inline and "range" not in request.headers
    return FileResponse(
        path,
        media_type="video/mp4",
        filename=job.result["file_name"],
        content_disposition_type="inline" if inline else "attachment",
        background=BackgroundTask(jobs.mark_downloaded, job) if full_download else None,
    )


@app.delete("/api/render/{job_id}", status_code=204)
def delete_render(job_id: str):
    job = jobs.get(job_id, "render")
    if job:
        jobs.cancel(job_id)
    return Response(status_code=204)


# ---- Transcription options ---------------------------------------------------------------


@app.get("/api/transcription/options")
def transcription_options():
    return engine_status()
