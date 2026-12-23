"""Runtime settings, overridable with CAPTIONCRAFT_* environment variables."""

import os
import tempfile
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader (KEY=VALUE lines). Real environment variables win.

    Lets settings live in backend/.env without adding a dependency.
    """
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


_load_dotenv(BACKEND_DIR / ".env")


def _env(name: str, default: str) -> str:
    return os.getenv(f"CAPTIONCRAFT_{name}", default)


def _env_int(name: str, default: int) -> int:
    return int(_env(name, str(default)))


def _env_bool(name: str, default: bool) -> bool:
    return _env(name, "1" if default else "0").lower() in {"1", "true", "yes", "on"}


# Speech-to-text (faster-whisper) – the default engine
WHISPER_MODEL = _env("WHISPER_MODEL", "large-v3-turbo")  # used for "auto" model preference
WHISPER_MODELS = ("small", "medium", "large-v3-turbo", "large-v3")
MIXED_STRATEGY = _env("MIXED_STRATEGY", "tamil")
MIXED_PROMPT = os.getenv("CAPTIONCRAFT_MIXED_PROMPT")
INDICXLIT_PYTHON = _env("INDICXLIT_PYTHON", "")
_demucs = BACKEND_DIR / "models/demucs-env/Scripts/python.exe"
_demucs_cache = BACKEND_DIR / "models/torch"
if _demucs.is_file() and (_demucs_cache / "hub/checkpoints/955717e8-8726e21a.th").is_file():
    os.environ.setdefault("TORCH_HOME", str(_demucs_cache))
    DEMUCS_PYTHON = _env("DEMUCS_PYTHON", str(_demucs))
else:
    DEMUCS_PYTHON = _env("DEMUCS_PYTHON", "")
WHISPER_CONDITION_ON_PREVIOUS_TEXT = _env_bool("WHISPER_CONDITION_ON_PREVIOUS_TEXT", False)
WHISPER_DEVICE = _env("WHISPER_DEVICE", "auto")  # "auto", "cpu" or "cuda"
# "auto" = int8 on CPU, int8_float16 on CUDA (int8 weights, fp16 activations: fast with no accuracy loss on GPUs).
WHISPER_COMPUTE_TYPE = _env("WHISPER_COMPUTE_TYPE", "auto")
WHISPER_BEAM_SIZE = _env_int("WHISPER_BEAM_SIZE", 5)
# Speech chunking (Silero VAD): pauses this long split chunks; the padding keeps word onsets/endings
# that VAD marks as silence, so captions and cuts do not clip the start or end of a word.
VAD_MIN_SILENCE_MS = _env_int("VAD_MIN_SILENCE_MS", 250)
VAD_SPEECH_PAD_MS = _env_int("VAD_SPEECH_PAD_MS", 200)
MODEL_DIR = Path(_env("MODEL_DIR", str(BACKEND_DIR / "models")))
PRELOAD_MODEL = _env_bool("PRELOAD_MODEL", False)

# Uploads
MAX_UPLOAD_BYTES = _env_int("MAX_UPLOAD_MB", 500) * 1024 * 1024
ALLOWED_EXTENSIONS = {".mp4", ".mov", ".webm"}

# Temporary files and job lifecycle
TEMP_ROOT = Path(_env("TEMP_DIR", str(Path(tempfile.gettempdir()) / "captioncraft")))
# A processing job is cancelled if the client stops polling for this long.
ABANDON_AFTER_SECONDS = _env_int("ABANDON_AFTER_SECONDS", 90)
# Finished results are kept in memory this long so the client can fetch them.
RESULT_TTL_SECONDS = _env_int("RESULT_TTL_SECONDS", 600)
# Leftover temp directories (e.g. from a crash) older than this are removed.
ORPHAN_DIR_SECONDS = _env_int("ORPHAN_DIR_SECONDS", 3600)
SWEEP_INTERVAL_SECONDS = _env_int("SWEEP_INTERVAL_SECONDS", 30)
FFMPEG_TIMEOUT_SECONDS = _env_int("FFMPEG_TIMEOUT_SECONDS", 900)

CORS_ORIGINS = [
    origin.strip()
    for origin in _env("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]

# ---- Phase 4: AI creative text (optional) ----
# Any OpenAI-compatible chat-completions server works: Ollama
# (http://127.0.0.1:11434/v1), LM Studio, llama.cpp, vLLM, or a hosted
# provider. Nothing is called unless AI_BASE_URL and AI_VISION_MODEL are set.
AI_BASE_URL = _env("AI_BASE_URL", "").rstrip("/")
AI_API_KEY = _env("AI_API_KEY", "")  # Optional – local servers usually need none.
AI_VISION_MODEL = _env("AI_VISION_MODEL", "")  # Must accept image input.
AI_TEXT_MODEL = _env("AI_TEXT_MODEL", "") or AI_VISION_MODEL
AI_TIMEOUT_SECONDS = _env_int("AI_TIMEOUT_SECONDS", 180)

# Frame sampling for video analysis
ANALYSIS_MAX_FRAMES = _env_int("ANALYSIS_MAX_FRAMES", 8)
ANALYSIS_MAX_SCENES = _env_int("ANALYSIS_MAX_SCENES", 12)
ANALYSIS_FRAME_WIDTH = _env_int("ANALYSIS_FRAME_WIDTH", 512)
ANALYSIS_SCENE_THRESHOLD = float(_env("ANALYSIS_SCENE_THRESHOLD", "0.3"))

# ---- Phase 5: rendering / export ----
FONT_DIR = Path(_env("FONT_DIR", str(BACKEND_DIR / "fonts")))
# Longest video that may be exported, in seconds.
MAX_RENDER_SECONDS = _env_int("MAX_RENDER_SECONDS", 30 * 60)
# Finished exports are deleted this long after completion if never downloaded…
RENDER_RETENTION_SECONDS = _env_int("RENDER_RETENTION_SECONDS", 30 * 60)
# …or this long after a completed download (allows a retry if the browser download failed).
RENDER_DOWNLOAD_GRACE_SECONDS = _env_int("RENDER_DOWNLOAD_GRACE_SECONDS", 5 * 60)
# Renders run on their own worker(s) so a long export doesn't block captioning.
RENDER_CONCURRENCY = _env_int("RENDER_CONCURRENCY", 1)
RENDER_THREADS = _env_int("RENDER_THREADS", 0)  # 0 = let x264 decide
# Safety limits for the render specification sent by the editor.
MAX_RENDER_ITEMS = _env_int("MAX_RENDER_ITEMS", 2000)
MAX_RENDER_EVENTS = _env_int("MAX_RENDER_EVENTS", 400_000)
