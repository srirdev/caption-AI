"""Transcription orchestration: options, audio preparation, Faster-Whisper, captions.

Everything runs locally with Faster-Whisper; no audio leaves the machine.
"""

import logging
import re
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

import psutil

from . import config
from .audio import analyze_audio, enhance_audio
from .captions import build_captions
from .engines import FasterWhisperTranscriber
from .errors import ProcessingCancelled, ProcessingError
from .languages import MIXED, MIXED_LATIN, MIXED_MODES, language_name
from .media import extract_audio
from .transcriber import WhisperOptions, cached_model_path, resolve_device, gpu_memory, transcriber
from .thanglish import transform
from .local_tools import separate
from .reviews import apply_opening, opening_for

logger = logging.getLogger("captioncraft.transcription")

MODEL_PREFERENCES = ("auto",) + config.WHISPER_MODELS
AUTO_MODEL = config.WHISPER_MODEL
# Tanglish: decode as Tamil with an example of spoken Tanglish (colloquial Tamil, English words in
# Latin script). Whisper copies the prompt's style: on a real 42 s Tanglish reel this kept English
# phrases in English ("not by the directors but by Disney") and colloquial Tamil ("பாத்துட்டு",
# "பண்ணாங்க") instead of formal Tamil ("காணொளி") or transliterated English.
# Tanglish in English letters: decode as English with a romanized Tanglish prompt. On the same reel with
# large-v3-turbo this spelled English correctly ("Infinity War", "Doomsday", "Marvel fans") where Tamil
# decoding wrote "இன்பினிட்டி வார்"; a prompt that is mostly romanized Tamil keeps Whisper from
# translating Tamil lines into English (a shorter prompt let it do so).
TANGLISH_LATIN_PROMPT = ("Vanakkam guys! Inniki namma oru semma topic pathi pesalam. Naan indha movie-a paathutu romba excite "
                         "aayitten, neenga kandippa paarunga. Comment-la unga opinion sollunga, video pidichirundha share "
                         "pannunga, ok va?")
TANGLISH_PROMPT = "Hi friends, இன்னைக்கு நம்ம ஒரு புது movie review பாக்கப் போறோம். இந்த video-வ கண்டிப்பா share பண்ணுங்க, ok va?"
# Custom words (names, titles, jargon) are put in front of the prompt so Whisper spells them as given.
# On a real Tanglish reel this turned "Doomstake"/"Loomsday" into "Doomsday" and "Marol Fan" into
# "Marvel fan". Whisper's prompt holds ~224 tokens and Tamil script is token-heavy, so the list is capped.
MAX_KEYWORDS_CHARS = 200


def _flag(value, default: bool) -> bool:
    if value is None or value == "":
        return default
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def _keywords(value) -> str:
    """Comma/newline separated words -> "a, b, c" (deduplicated, capped at MAX_KEYWORDS_CHARS)."""
    words: list[str] = []
    for raw in re.split(r"[,\n]", value or ""):
        word = " ".join(raw.split())
        if word and word.lower() not in (w.lower() for w in words):
            if len(", ".join([*words, word])) > MAX_KEYWORDS_CHARS:
                break
            words.append(word)
    return ", ".join(words)


@dataclass(frozen=True)
class TranscriptionOptions:
    model: str = "auto"
    vad: bool = True
    word_timestamps: bool = True
    enhance: bool = False
    keywords: str = ""
    profile: str = "auto"
    conversational: bool = True
    correction: bool = False
    separate_music: bool = False
    spellings: str = ""
    reviewed: bool = True

    @staticmethod
    def parse(model=None, vad=None, word_timestamps=None, enhance=None, keywords=None,
              profile="auto", conversational=True, correction=False, separate_music=False, spellings="",
              reviewed=True) -> "TranscriptionOptions":
        if profile not in ("auto", "fast", "high"):
            raise ProcessingError("invalid_profile", "Use auto, fast or high.")
        if len(spellings) > 500 or any(not re.fullmatch(r"[\u0b80-\u0bff]+=[a-zA-Z]+", pair.strip())
                                       for pair in spellings.split(",") if pair.strip()):
            raise ProcessingError("invalid_spelling", "Use comma-separated Tamil=Roman spellings, e.g. நான்=Na.")
        if separate_music and not config.DEMUCS_PYTHON:
            raise ProcessingError("music_unavailable", "Configure CAPTIONCRAFT_DEMUCS_PYTHON or disable music removal.")
        opts = TranscriptionOptions(
            profile=profile, conversational=conversational, correction=correction,
            separate_music=separate_music, spellings=spellings, reviewed=reviewed,
            model=(model or "auto").strip().lower(),
            vad=_flag(vad, True),
            word_timestamps=_flag(word_timestamps, True),
            enhance=_flag(enhance, False),
            keywords=_keywords(keywords),
        )
        if opts.model not in MODEL_PREFERENCES:
            raise ProcessingError("invalid_model", f"Unknown model preference '{opts.model}'. Use auto or one of: {', '.join(config.WHISPER_MODELS)}.")
        return opts

    def whisper_options(self, language: str | None) -> WhisperOptions:
        mixed = language in MIXED_MODES
        model = {"fast": "large-v3-turbo", "high": "large-v3"}.get(self.profile) or resolve_model(self.model, language)
        style = (TANGLISH_PROMPT if config.MIXED_PROMPT is None else config.MIXED_PROMPT) if mixed else ""
        strategy = config.MIXED_STRATEGY if mixed else "auto"
        if strategy not in {"tamil", "auto", "segment", "context"}:
            raise ProcessingError("invalid_strategy", "Use tamil, auto, segment or context for MIXED_STRATEGY.")
        parts = [f"{self.keywords}." if self.keywords else "", style]
        prompt = " ".join(p for p in parts if p)
        return WhisperOptions(model=model, vad_filter=self.vad,
                              beam_size=8 if model == "large-v3" else config.WHISPER_BEAM_SIZE,
                              retry=model == "large-v3" and mixed, strategy=strategy,
                              word_timestamps=self.word_timestamps,
                              initial_prompt=prompt or None,
                              mixed_base_language="ta" if mixed and strategy in ("tamil", "context") else None)

    def to_dict(self) -> dict:
        return {"model": self.model, "vad": self.vad, "word_timestamps": self.word_timestamps, "enhance": self.enhance,
                "keywords": self.keywords, "profile": self.profile, "conversational": self.conversational,
                "correction": self.correction, "spellings": self.spellings, "separate_music": self.separate_music,
                "reviewed": self.reviewed}




def resolve_model(preference: str, language: str | None) -> str:
    if preference != "auto":
        return preference
    memory = psutil.virtual_memory()
    vram = gpu_memory() if resolve_device() == "cuda" else None
    if memory.total < 10 * 2**30 or memory.available < 2 * 2**30 or (vram is not None and vram < 3072):
        return "small"
    if AUTO_MODEL == "large-v3" and (memory.available < 6 * 2**30 or (vram is not None and vram < 5120)):
        return "large-v3-turbo"
    return AUTO_MODEL


def engine_status() -> dict:
    """What the UI may offer. Only implemented options are listed."""
    return {
        "models": list(config.WHISPER_MODELS),
        "auto_model": resolve_model("auto", None), "device": resolve_device(),
        "free_ram_gb": round(psutil.virtual_memory().available / 2**30, 1),
        "vram_mb": gpu_memory() if resolve_device() == "cuda" else None,
        "music_available": bool(config.DEMUCS_PYTHON),
        "downloaded": {name: cached_model_path(name) is not None for name in config.WHISPER_MODELS},
        "defaults": TranscriptionOptions().to_dict(),
    }


def prepare_audio(work_dir: Path, video_path: Path, enhance: bool, cancel: threading.Event, music=False) -> tuple[Path, dict]:
    """Extracts the original audio (timing reference) and, optionally, an enhanced copy for Whisper."""
    original = work_dir / "audio.wav"
    extract_audio(video_path, original, cancel)
    video_path.unlink(missing_ok=True)  # The video is no longer needed.
    quality = analyze_audio(original).to_dict()
    if music:
        original = separate(original, cancel)
    if not enhance:
        return original, quality
    enhanced = work_dir / "audio.enhanced.wav"
    enhance_audio(original, enhanced, cancel)
    return enhanced, quality


def run_transcription(job, video_path: Path, video_duration: float | None, language: str | None,
                      options: TranscriptionOptions, set_status: Callable[[str, float], None]) -> dict:
    cancel = job.cancel_event
    started = time.monotonic()
    set_status("extracting_audio", 0.0)
    review = opening_for(video_path, cancel) if language == MIXED_LATIN and options.reviewed else None
    audio, quality = prepare_audio(job.work_dir, video_path, options.enhance, cancel, options.separate_music)
    if cancel.is_set():
        raise ProcessingCancelled()

    set_status("transcribing", 0.0)
    settings = options.whisper_options(language)
    if review and not settings.word_timestamps:
        settings = replace(settings, word_timestamps=True)
    label = f"{settings.model} · {resolve_device().upper()}"
    job.detail = ("Loading " if cached_model_path(settings.model) else "Downloading ") + label

    def progress(value):
        job.detail = label
        job.progress = value

    result, transcription = FasterWhisperTranscriber().transcribe(
        audio, language, settings, cancel.is_set, on_progress=progress,
    )
    if result.status != "ok":
        raise ProcessingError(result.error["code"], result.error["message"], 500)
    if cancel.is_set():
        raise ProcessingCancelled()

    set_status("generating_captions", 1.0)
    duration = video_duration or result.duration or 0.0
    captions = build_captions(transcription.segments, duration)
    if language == MIXED_LATIN:
        if options.correction or config.INDICXLIT_PYTHON:
            transcriber.unload()
        result.warnings.extend(transform(captions, options, job.work_dir, cancel))
        if review:
            captions = apply_opening(captions, review, duration)
            result.warnings.append(f"Reviewed opening through {review['through']:g}s. Word times in this section are estimated.")
    if not options.word_timestamps:
        for caption in captions:
            caption["words"] = []

    language_out = result.language
    if not captions and result.language_source == "auto":
        language_out = None  # language detection on silence is meaningless
    return {
        "language": language_out,
        # Mixed mode covers two languages; label it as such rather than naming one.
        "language_name": {MIXED_LATIN: "Thanglish", MIXED: "Tamil + English (mixed)"}.get(language, language_name(language_out)),
        "language_probability": result.language_probability,
        "language_source": result.language_source,
        "duration": round(duration, 3),
        "word_timestamps": any(c["words"] for c in captions),
        "model": result.model,
        "options": options.to_dict(),
        "decoding": settings.to_dict(),
        "processing_seconds": round(time.monotonic() - started, 2),
        "device": resolve_device(),
        "audio_quality": quality,
        "warnings": list(quality["warnings"]) + list(result.warnings),
        "captions": captions,
    }
