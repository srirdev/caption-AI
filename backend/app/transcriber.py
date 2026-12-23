"""Speech-to-text using faster-whisper (a CTranslate2 port of OpenAI Whisper).

Runs fully locally and is the default engine. Model weights are downloaded
once from Hugging Face on first use (no API key required) and cached in
config.MODEL_DIR.

Only one Whisper model is kept in memory: requesting a different size
(small / medium / large-v3-turbo / large-v3) releases the previous model first, so a 16 GB machine never
holds two models at once. The loaded model is reused across jobs.

Word timestamps always come from Whisper itself. `sanitize_words` repairs
only sub-50 ms overlaps; anything else that is invalid makes that segment
fall back to segment-level timing – timestamps are never interpolated.
"""

import gc
import logging
import math
import re
import subprocess
import shutil
from functools import lru_cache
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np

from . import config
from .audio import read_wav
from .errors import ProcessingCancelled, ProcessingError
from .languages import MIXED_MODES, SUPPORTED_LANGUAGES

logger = logging.getLogger("captioncraft.transcriber")

SAMPLE_RATE = 16000
# Seconds of speech used for automatic language detection.
LANGUAGE_DETECTION_SEGMENTS = 2
# Overlaps between consecutive words up to this size are clamped; larger ones invalidate the segment's word timings.
MAX_WORD_OVERLAP = 0.05
# Short-chunk decoding: speech is grouped at natural pauses into chunks of at most CHUNK_SECONDS and
# each chunk is decoded on its own. With whole-file 30 s windows, fast code-switched speech made
# Whisper loop on one phrase and silently drop the first 24 s of a 42 s Tanglish clip; decoded
# in <= 9 s chunks the same clip came out complete with no repeats.
CHUNK_SECONDS = 9.0
# A single pause-free stretch longer than this is cut into equal parts (rare: speech without breath pauses).
MAX_REGION_SECONDS = 15.0


@dataclass
class TranscribedWord:
    text: str
    start: float
    end: float
    probability: float | None


@dataclass
class TranscribedSegment:
    start: float
    end: float
    text: str
    words: list[TranscribedWord] = field(default_factory=list)


@dataclass
class Transcription:
    language: str | None
    language_probability: float | None
    language_source: str  # "auto", "manual" or "mixed"
    duration: float
    segments: list[TranscribedSegment]
    model: str = config.WHISPER_MODEL
    word_timing_issues: int = 0  # segments whose word timings were invalid and dropped
    settings: dict = field(default_factory=dict)


@dataclass(frozen=True)
class WhisperOptions:
    """Decoding options. Defaults reproduce the production configuration."""

    model: str = config.WHISPER_MODEL
    beam_size: int = config.WHISPER_BEAM_SIZE
    vad_filter: bool = True
    word_timestamps: bool = True
    condition_on_previous_text: bool = config.WHISPER_CONDITION_ON_PREVIOUS_TEXT
    mixed_language: bool = False  # per-segment language detection for code-switched speech
    initial_prompt: str | None = None
    # Greedy/beam decoding at temperature 0 only. Whisper's default fallback re-decodes low-confidence
    # windows at 5 more temperatures; on Tamil that made transcription ~4x slower (112 s vs 26.5 s for
    # 33 s of speech) without improving accuracy (WER 34.8% vs 32.6%).
    temperature: float = 0.0
    # Mixed mode: decode with this base language (plus the prompt) instead of per-segment detection.
    mixed_base_language: str | None = None
    # Decode pause-aligned short chunks independently (see CHUNK_SECONDS); False = one whole-file pass.
    chunked: bool = True
    # Mild penalty against repeating tokens; with chunking it stops the remaining phrase loops.
    repetition_penalty: float = 1.1
    strategy: str = "segment"
    retry: bool = False
    chunk_seconds: float = CHUNK_SECONDS
    overlap: float = 0.0

    def to_dict(self) -> dict:
        return {
            "model": self.model, "beam_size": self.beam_size, "vad_filter": self.vad_filter,
            "word_timestamps": self.word_timestamps, "condition_on_previous_text": self.condition_on_previous_text,
            "mixed_language": self.mixed_language, "initial_prompt": bool(self.initial_prompt), "temperature": self.temperature,
            "mixed_base_language": self.mixed_base_language, "chunked": self.chunked,
            "repetition_penalty": self.repetition_penalty,
            "strategy": self.strategy, "retry": self.retry, "chunk_seconds": self.chunk_seconds, "overlap": self.overlap,
        }


def plan_chunks(audio: np.ndarray, keep_gaps: bool, max_seconds: float = CHUNK_SECONDS) -> list[tuple[int, int]]:
    """Sample ranges to decode, cut only at pauses found by Silero VAD.

    `keep_gaps=False` (VAD on): chunks cover speech only, so silence and music-only parts are skipped.
    `keep_gaps=True` (VAD off): chunk boundaries still sit in pauses, but together they cover the whole file.
    """
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    total = len(audio)
    limit = int(max_seconds * SAMPLE_RATE)
    hard = int(MAX_REGION_SECONDS * SAMPLE_RATE)
    regions: list[tuple[int, int]] = []
    for region in get_speech_timestamps(audio, VadOptions(min_silence_duration_ms=config.VAD_MIN_SILENCE_MS, speech_pad_ms=config.VAD_SPEECH_PAD_MS)):
        start, end = int(region["start"]), int(region["end"])
        parts = max(1, math.ceil((end - start) / hard))
        step = (end - start) / parts
        regions += [(start + round(i * step), start + round((i + 1) * step)) for i in range(parts)]

    chunks: list[list[int]] = []
    for start, end in regions:
        if chunks and end - chunks[-1][0] <= limit:
            chunks[-1][1] = end
        else:
            chunks.append([start, end])

    if keep_gaps:
        if not chunks:
            return [(i, min(i + hard, total)) for i in range(0, total, hard)] if total else []
        chunks[0][0] = 0
        for previous, current in zip(chunks, chunks[1:]):
            current[0] = previous[1]
        chunks[-1][1] = total
    return [(a, b) for a, b in chunks if b > a]


def load_wav(path) -> np.ndarray:
    """Reads the 16 kHz mono 16-bit WAV produced by media.extract_audio as float32.

    Reading it directly avoids faster-whisper's PyAV decoder, which is
    incompatible with PyAV >= 17.
    """
    return read_wav(path)


def cached_model_path(name: str) -> str | None:
    """Local folder of a fully downloaded model in MODEL_DIR, or None (no network access)."""
    from faster_whisper.utils import download_model

    try:
        path = download_model(name, local_files_only=True, cache_dir=str(config.MODEL_DIR))
    except Exception:  # noqa: BLE001 – not in the cache
        return None
    return path if (Path(path) / "model.bin").exists() else None


@lru_cache(maxsize=1)
def resolve_device() -> str:
    if config.WHISPER_DEVICE != "auto":
        return config.WHISPER_DEVICE
    import ctranslate2

    if ctranslate2.get_cuda_device_count():
        try:
            if {"float16", "int8_float16"} & ctranslate2.get_supported_compute_types("cuda"):
                return "cuda"
        except RuntimeError:
            logger.warning("CUDA unavailable; selecting CPU", exc_info=True)
    return "cpu"


def gpu_memory(metric="total"):
    executable = shutil.which("nvidia-smi")
    if not executable:
        return None
    try:
        value = subprocess.check_output([executable, "-i", "0", f"--query-gpu=memory.{metric}",
                                         "--format=csv,noheader,nounits"], timeout=3, text=True)
        return int(value.strip())
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def resolve_compute_type(device: str) -> str:
    if config.WHISPER_COMPUTE_TYPE != "auto":
        return config.WHISPER_COMPUTE_TYPE
    if device == "cpu":
        return "int8"
    import ctranslate2
    return "int8_float16" if "int8_float16" in ctranslate2.get_supported_compute_types(device) else "float16"


def has_letter_loop(text):
    """Catch runaway letters, including repeated Tamil consonants with pulli."""
    return bool(re.search(r"([A-Za-z\u0b85-\u0bb9]\u0bcd?)\1{9,}", text))


def quality(segments):
    if not segments:
        return float("-inf"), False
    scores = []
    suspect = False
    for segment in segments:
        probabilities = [word.probability for word in segment.words or [] if word.probability is not None]
        confidence = sum(probabilities) / len(probabilities) if probabilities else 1.0
        tokens = segment.text.casefold().split()
        loop = len(tokens) >= 8 and len(set(tokens)) <= len(tokens) / 3
        weak = segment.avg_logprob < -0.9 or confidence < 0.55
        compressed = segment.compression_ratio > 2.4
        suspect |= weak or compressed or (loop and confidence < 0.8) or segment.no_speech_prob > 0.65
        scores.append(segment.avg_logprob + confidence - segment.no_speech_prob - 0.4 * compressed)
    return sum(scores) / len(scores), suspect


def decode_chunk(model, samples, decode, options, cancelled):
    def run(settings):
        iterator, info = model.transcribe(samples, **settings)
        segments = []
        for segment in iterator:
            if cancelled():
                raise ProcessingCancelled()
            segments.append(segment)
        return segments, info

    first, info = run(decode)
    runaway = any(has_letter_loop(segment.text) for segment in first)
    if (options.retry or runaway) and not cancelled():
        score, suspect = quality(first)
        if suspect or runaway:
            alternate = dict(decode, temperature=[0.0, 0.2, 0.4], initial_prompt=None,
                             condition_on_previous_text=False)
            if options.mixed_base_language:
                alternate["language"] = options.mixed_base_language
            retry, retry_info = run(alternate)
            if (retry and not any(has_letter_loop(segment.text) for segment in retry)
                    and quality(retry)[0] > score + (0.15 if not runaway else -0.15)
                    and retry[0].start <= first[0].start + 0.35
                    and retry[-1].end >= first[-1].end - 0.35
                    and sum(len(item.text.split()) for item in retry) >= sum(len(item.text.split()) for item in first)):
                return retry, retry_info
    return first, info


def sanitize_words(words: list[TranscribedWord], duration: float) -> tuple[list[TranscribedWord], bool]:
    """Validates one segment's word timings. Returns (words, ok).

    ok=False means the timings were unusable and the caller should keep
    segment-level timing only (returned list is empty).
    """
    cleaned: list[TranscribedWord] = []
    for word in words:
        if not word.text.strip():
            continue
        if not (math.isfinite(word.start) and math.isfinite(word.end)):
            return [], False
        start = min(max(word.start, 0.0), duration)
        end = min(max(word.end, 0.0), duration)
        if end < start:
            return [], False
        if cleaned and start < cleaned[-1].end:
            if cleaned[-1].end - start > MAX_WORD_OVERLAP:
                return [], False
            start = min(cleaned[-1].end, end)
        cleaned.append(TranscribedWord(word.text, start, end, word.probability))
    return cleaned, True


class Transcriber:
    def __init__(self) -> None:
        self._model = None
        self._model_name: str | None = None
        self._load_lock = threading.Lock()
        self._run_lock = threading.Lock()
        self.status = "not_loaded"  # not_loaded | loading | ready | error
        self.error: str | None = None
        self.device: str | None = None

    @property
    def model_name(self) -> str | None:
        return self._model_name

    def unload(self):
        with self._run_lock, self._load_lock:
            self._model = self._model_name = self.device = None
            self.status = "not_loaded"
            gc.collect()

    def load(self, model_name: str | None = None):
        name = model_name or config.WHISPER_MODEL
        if name not in config.WHISPER_MODELS:
            raise ProcessingError("invalid_model", f"Unsupported Whisper model '{name}'.")
        with self._load_lock:
            if self._model is not None and self._model_name == name:
                return self._model
            if self._model is not None:
                # Release the previous model before loading another one.
                logger.info("Unloading whisper model %s", self._model_name)
                self._model = None
                self._model_name = None
                gc.collect()
            self.status = "loading"
            started = time.monotonic()
            try:
                from faster_whisper import WhisperModel

                config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
                device = resolve_device()
                compute_type = resolve_compute_type(device)
                # A cached model is loaded from its folder, so it works offline; otherwise it is
                # downloaded into MODEL_DIR on first use.
                self._model = WhisperModel(
                    cached_model_path(name) or name,
                    device=device,
                    compute_type=compute_type,
                    download_root=str(config.MODEL_DIR),
                )
                self._model_name = name
                self.device = self._model.model.device
                self.status = "ready"
                self.error = None
                logger.info("Loaded whisper model %s on %s (%s) in %.1fs", name, self.device, compute_type,
                            time.monotonic() - started)
            except Exception as exc:  # noqa: BLE001 – surfaced through /api/health
                self.status = "error"
                self.error = str(exc)
                logger.exception("Failed to load whisper model %s", name)
                raise ProcessingError(
                    "model_unavailable",
                    f"Could not load {name}. Check the model download, disk space, RAM and CUDA libraries, or select Small.",
                    status_code=503,
                ) from exc
            return self._model

    def transcribe(
        self,
        audio_path,
        language: str | None,
        on_progress: Callable[[float], None],
        is_cancelled: Callable[[], bool],
        options: WhisperOptions | None = None,
    ) -> Transcription:
        """`language`: a supported code, None for auto-detect, or a MIXED_MODES value for code-switched speech."""
        options = options or WhisperOptions()
        audio = load_wav(audio_path)
        duration = len(audio) / SAMPLE_RATE

        # One transcription at a time: Whisper already uses every CPU core.
        with self._run_lock:
            model = self.load(options.model)
            if is_cancelled():
                raise ProcessingCancelled()

            mixed = language in MIXED_MODES or options.mixed_language
            language_source = "mixed" if mixed else "manual"
            language_probability = None
            decode_language = (options.mixed_base_language if mixed else language) or None
            chunks = (plan_chunks(audio, keep_gaps=not options.vad_filter, max_seconds=options.chunk_seconds)
                      if options.chunked else [(0, len(audio))])
            if language is None and not mixed:
                language_source = "auto"
                sample = np.concatenate([audio[start:end] for start, end in chunks[:6]]) if chunks else audio[:0]
                decode_language, language_probability = self._detect_language(model, sample) if sample.size else (None, None)
                if decode_language is None:
                    # VAD found no speech at all.
                    return Transcription(None, None, "auto", duration, [], options.model, 0, options.to_dict())

            decode = dict(
                language=decode_language,
                task="transcribe",
                beam_size=options.beam_size,
                word_timestamps=options.word_timestamps,
                condition_on_previous_text=options.condition_on_previous_text,
                multilingual=mixed and options.strategy == "segment" and not options.mixed_base_language,
                initial_prompt=options.initial_prompt,
                temperature=options.temperature,
                repetition_penalty=options.repetition_penalty,
            )
            if not options.chunked:
                decode["vad_filter"] = options.vad_filter

            segments: list[TranscribedSegment] = []
            timing_issues = 0
            info = None
            for chunk_start, chunk_end in chunks:
                if is_cancelled():
                    raise ProcessingCancelled()
                padding = int(options.overlap * SAMPLE_RATE) if options.word_timestamps else 0
                left = max(0, chunk_start - padding)
                offset = left / SAMPLE_RATE
                samples = audio[left:chunk_end + padding]
                if mixed and options.strategy == "context":
                    detected, probability = self._detect_language(model, samples)
                    decode["language"] = "en" if detected == "en" and probability >= 0.85 else "ta"
                segments_iter, info = decode_chunk(model, samples, decode, options, is_cancelled)
                # The generator decodes lazily, so cancellation is checked between segments.
                for segment in segments_iter:
                    if is_cancelled():
                        raise ProcessingCancelled()
                    raw_words = [
                        TranscribedWord(w.word, float(w.start) + offset, float(w.end) + offset,
                                        float(w.probability) if w.probability is not None else None)
                        for w in (segment.words or [])
                    ]
                    lower, upper = chunk_start / SAMPLE_RATE, chunk_end / SAMPLE_RATE
                    if padding and raw_words:
                        raw_words = [word for word in raw_words if lower <= (word.start + word.end) / 2 < upper]
                        if not raw_words:
                            continue
                    words, ok = sanitize_words(raw_words, duration)
                    if not ok:
                        timing_issues += 1
                    start = min(upper, max(float(segment.start) + offset, lower, segments[-1].end if segments else 0))
                    end = min(float(segment.end) + offset, upper)
                    text = "".join(word.text for word in raw_words) if padding and raw_words else segment.text
                    if end <= start:
                        if padding and not raw_words:
                            continue
                        if segments and segments[-1].end >= start:
                            segments[-1].text += text
                            segments[-1].words = []
                            timing_issues += 1
                            continue
                        end, words = start, []
                    for word in words:
                        word.start = min(end, max(start, word.start))
                        word.end = min(end, max(word.start, word.end))
                    segments.append(TranscribedSegment(start, end, text, words))
                    if duration > 0:
                        on_progress(min(end / duration, 1.0))
                if duration > 0:
                    on_progress(min(chunk_end / SAMPLE_RATE / duration, 1.0))

        if mixed:
            # faster-whisper detects per segment; report the dominant script mix rather than guess one language.
            decode_language = info.language if info and info.language in SUPPORTED_LANGUAGES else None
        if timing_issues:
            logger.info("Dropped invalid word timings in %d segment(s)", timing_issues)
        return Transcription(
            decode_language, language_probability, language_source, duration, segments,
            options.model, timing_issues, options.to_dict(),
        )

    @staticmethod
    def _detect_language(model, audio) -> tuple[str | None, float | None]:
        """Detects the spoken language, restricted to the languages the product supports.

        Restricting the candidates avoids common confusions between closely
        related languages that the product does not offer (e.g. Tamil audio
        being labelled as another Dravidian or Indic language).
        """
        try:
            _top, _top_prob, all_probs = model.detect_language(
                audio,
                vad_filter=False,
                language_detection_segments=LANGUAGE_DETECTION_SEGMENTS,
            )
        except ValueError:
            # np.concatenate of zero VAD chunks: there is no speech.
            return None, None

        candidates = [(code, prob) for code, prob in all_probs if code in SUPPORTED_LANGUAGES]
        if not candidates:
            return None, None
        total = sum(prob for _code, prob in candidates) or 1.0
        code, prob = max(candidates, key=lambda item: item[1])
        # Report confidence relative to the supported languages.
        return code, prob / total


transcriber = Transcriber()
