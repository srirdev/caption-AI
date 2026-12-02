"""FFmpeg helpers: a cancellable runner and audio extraction."""

import os
import shutil
import subprocess
import threading
import time
from functools import lru_cache
from pathlib import Path
from typing import Callable

from . import config
from .errors import ProcessingCancelled, ProcessingError

# Leading-bytes signatures: MP4/QuickTime atoms and the WebM (EBML) header.
_MP4_ATOMS = {b"ftyp", b"moov", b"mdat", b"free", b"skip", b"wide", b"pnot"}
_EBML_MAGIC = b"\x1a\x45\xdf\xa3"


def looks_like_video(head: bytes) -> bool:
    if len(head) < 12:
        return False
    return head[:4] == _EBML_MAGIC or head[4:8] in _MP4_ATOMS


@lru_cache(maxsize=1)
def get_ffmpeg_exe() -> str:
    """Prefers an explicit setting, then ffmpeg on PATH, then the imageio-ffmpeg binary."""
    explicit = os.getenv("CAPTIONCRAFT_FFMPEG")
    if explicit:
        return explicit
    on_path = shutil.which("ffmpeg")
    if on_path:
        return on_path
    import imageio_ffmpeg

    return imageio_ffmpeg.get_ffmpeg_exe()


def ffmpeg_available() -> bool:
    try:
        return Path(get_ffmpeg_exe()).exists()
    except Exception:
        return False


def run_ffmpeg(
    args: list[str],
    cancel_event: threading.Event,
    timeout_code: str,
    timeout_message: str,
    *,
    env: dict[str, str] | None = None,
    on_stdout_line: Callable[[str], None] | None = None,
    cwd: Path | None = None,
) -> tuple[int, str]:
    """Runs ffmpeg with cancellation and a time limit. Returns (exit code, stderr).

    `env` adds/overrides environment variables; `on_stdout_line` receives each
    stdout line (e.g. from `-progress pipe:1`).
    """
    command = [get_ffmpeg_exe(), "-hide_banner", "-nostdin", *args]
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    process = subprocess.Popen(
        command,
        stdout=subprocess.PIPE if on_stdout_line else subprocess.DEVNULL,
        stderr=subprocess.PIPE,
        creationflags=creationflags,
        env={**os.environ, **env} if env else None,
        cwd=str(cwd) if cwd else None,
    )

    if on_stdout_line:
        def pump() -> None:
            for raw in process.stdout:
                try:
                    on_stdout_line(raw.decode("utf-8", errors="replace").strip())
                except Exception:  # noqa: BLE001 – a progress callback must not kill ffmpeg
                    pass

        threading.Thread(target=pump, daemon=True).start()

    # Drain stderr on a thread so a chatty ffmpeg can't block on a full pipe.
    stderr_chunks: list[bytes] = []
    reader = threading.Thread(target=lambda: stderr_chunks.append(process.stderr.read()), daemon=True)
    reader.start()

    deadline = time.monotonic() + config.FFMPEG_TIMEOUT_SECONDS
    try:
        while process.poll() is None:
            if cancel_event.is_set():
                raise ProcessingCancelled()
            if time.monotonic() > deadline:
                raise ProcessingError(timeout_code, timeout_message, status_code=500)
            time.sleep(0.05)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        reader.join(timeout=2)

    return process.returncode, b"".join(stderr_chunks).decode("utf-8", errors="replace")


def unreadable_video_error(stderr: str) -> ProcessingError | None:
    if "Invalid data found" in stderr or "moov atom not found" in stderr:
        return ProcessingError(
            "invalid_video",
            "The video file could not be read. It may be corrupted or incomplete.",
            status_code=422,
        )
    return None


def extract_audio(video_path: Path, audio_path: Path, cancel_event: threading.Event) -> None:
    """Extracts the first audio track as 16 kHz mono PCM WAV, which Whisper expects."""
    returncode, stderr = run_ffmpeg(
        [
            "-loglevel", "error",
            "-y",
            "-i", str(video_path),
            "-map", "0:a:0",
            "-vn",
            "-ac", "1",
            "-ar", "16000",
            "-c:a", "pcm_s16le",
            str(audio_path),
        ],
        cancel_event,
        "audio_extraction_failed",
        "Extracting audio took too long.",
    )

    if returncode != 0:
        if "matches no streams" in stderr or "does not contain any stream" in stderr:
            raise ProcessingError(
                "no_audio",
                "This video has no audio track, so there is no speech to caption.",
                status_code=422,
            )
        unreadable = unreadable_video_error(stderr)
        if unreadable:
            raise unreadable
        raise ProcessingError(
            "audio_extraction_failed", "FFmpeg could not extract audio from this video.", status_code=500
        )

    if not audio_path.exists() or audio_path.stat().st_size <= 44:  # 44 bytes = empty WAV header
        raise ProcessingError(
            "no_audio", "No audio could be extracted from this video.", status_code=422
        )
