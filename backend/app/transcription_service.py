"""Transcription orchestration: options, audio preparation, Faster-Whisper, captions.

Everything runs locally with Faster-Whisper; no audio leaves the machine.
"""

import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from . import config
from .audio import analyze_audio, enhance_audio
from .captions import build_captions
from .engines import FasterWhisperTranscriber
from .errors import ProcessingCancelled, ProcessingError
from .languages import language_name
from .media import extract_audio
from .transcriber import WhisperOptions

logger = logging.getLogger("captioncraft.transcription")

MODEL_PREFERENCES = ("auto",) + config.WHISPER_MODELS
# "auto" model preference. The benchmark (evaluation/reports/synthetic-full.md) showed medium
# cuts Tamil WER from 50% to 9%, but it runs 2-4x slower on this CPU, so speed wins by default:
# "auto" stays on the fast model and medium is the opt-in "Best" setting.
AUTO_MODEL = config.WHISPER_MODEL
# Tanglish: decode as Tamil with an example of spoken Tanglish (colloquial Tamil, English words in
# Latin script). Whisper copies the prompt's style: on a real 42 s Tanglish reel this kept English
# phrases in English ("not by the directors but by Disney") and colloquial Tamil ("பாத்துட்டு",
# "பண்ணாங்க") instead of formal Tamil ("காணொளி") or transliterated English.
TANGLISH_PROMPT = "Hi friends, இன்னைக்கு நம்ம ஒரு புது movie review பாக்கப் போறோம். இந்த video-வ கண்டிப்பா share பண்ணுங்க, ok va?"


def _flag(value, default: bool) -> bool:
    if value is None or value == "":
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class TranscriptionOptions:
    model: str = "auto"
    vad: bool = True
    word_timestamps: bool = True
    enhance: bool = False

    @staticmethod
    def parse(model=None, vad=None, word_timestamps=None, enhance=None) -> "TranscriptionOptions":
        opts = TranscriptionOptions(
            model=(model or "auto").strip().lower(),
            vad=_flag(vad, True),
            word_timestamps=_flag(word_timestamps, True),
            enhance=_flag(enhance, False),
        )
        if opts.model not in MODEL_PREFERENCES:
            raise ProcessingError("invalid_model", f"Unknown model preference '{opts.model}'. Use auto, small or medium.")
        return opts

    def whisper_options(self, language: str | None) -> WhisperOptions:
        mixed = language == "mixed"
        return WhisperOptions(model=resolve_model(self.model, language), vad_filter=self.vad,
                              word_timestamps=self.word_timestamps,
                              initial_prompt=TANGLISH_PROMPT if mixed else None,
                              mixed_base_language="ta" if mixed else None)

    def to_dict(self) -> dict:
        return {"model": self.model, "vad": self.vad, "word_timestamps": self.word_timestamps, "enhance": self.enhance}


def _downloaded(name: str) -> bool:
    return any(config.MODEL_DIR.glob(f"models--Systran--faster-whisper-{name}/snapshots/*/model.bin"))


def resolve_model(preference: str, language: str | None) -> str:
    return AUTO_MODEL if preference == "auto" else preference


def engine_status() -> dict:
    """What the UI may offer. Only implemented options are listed."""
    return {
        "models": list(config.WHISPER_MODELS),
        "auto_model": AUTO_MODEL,
        "downloaded": {name: _downloaded(name) for name in config.WHISPER_MODELS},
        "defaults": TranscriptionOptions().to_dict(),
    }


def prepare_audio(work_dir: Path, video_path: Path, enhance: bool, cancel: threading.Event) -> tuple[Path, dict]:
    """Extracts the original audio (timing reference) and, optionally, an enhanced copy for Whisper."""
    original = work_dir / "audio.wav"
    extract_audio(video_path, original, cancel)
    video_path.unlink(missing_ok=True)  # The video is no longer needed.
    quality = analyze_audio(original).to_dict()
    if not enhance:
        return original, quality
    enhanced = work_dir / "audio.enhanced.wav"
    enhance_audio(original, enhanced, cancel)
    return enhanced, quality


def run_transcription(job, video_path: Path, video_duration: float | None, language: str | None,
                      options: TranscriptionOptions, set_status: Callable[[str, float], None]) -> dict:
    cancel = job.cancel_event
    set_status("extracting_audio", 0.0)
    audio, quality = prepare_audio(job.work_dir, video_path, options.enhance, cancel)
    if cancel.is_set():
        raise ProcessingCancelled()

    set_status("transcribing", 0.0)
    result, transcription = FasterWhisperTranscriber().transcribe(
        audio, language, options.whisper_options(language), cancel.is_set,
        on_progress=lambda p: setattr(job, "progress", p),
    )
    if result.status != "ok":
        raise ProcessingError(result.error["code"], result.error["message"], 500)
    if cancel.is_set():
        raise ProcessingCancelled()

    set_status("generating_captions", 1.0)
    duration = video_duration or result.duration or 0.0
    captions = build_captions(transcription.segments, duration)
    if not options.word_timestamps:
        for caption in captions:
            caption["words"] = []

    language_out = result.language
    if not captions and result.language_source == "auto":
        language_out = None  # language detection on silence is meaningless
    return {
        "language": language_out,
        # Mixed mode covers two languages; label it as such rather than naming one.
        "language_name": "Tamil + English (mixed)" if language == "mixed" else (language_name(language_out) if language_out else None),
        "language_probability": result.language_probability,
        "language_source": result.language_source,
        "duration": round(duration, 3),
        "word_timestamps": any(c["words"] for c in captions),
        "model": result.model,
        "options": options.to_dict(),
        "processing_seconds": result.processing_seconds,
        "audio_quality": quality,
        "warnings": list(quality["warnings"]) + list(result.warnings),
        "captions": captions,
    }
