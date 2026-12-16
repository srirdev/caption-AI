"""Engine A – the existing local faster-whisper transcriber, wrapped in the shared result format."""

import logging
import time
from typing import Callable

from ..errors import ProcessingCancelled, ProcessingError
from ..transcriber import Transcription, WhisperOptions, transcriber
from .base import EngineResult, EngineSegment, EngineWord, failed, script_profile

ENGINE = "faster-whisper"


def to_engine_result(transcription: Transcription, seconds: float) -> EngineResult:
    segments = [
        EngineSegment(
            start=round(s.start, 3),
            end=round(s.end, 3),
            text=s.text.strip(),
            words=[EngineWord(w.text.strip(), round(w.start, 3), round(w.end, 3), round(w.probability, 3) if w.probability is not None else None)
                   for w in s.words],
        )
        for s in transcription.segments
    ]
    text = " ".join(s.text for s in segments if s.text).strip()
    warnings = []
    if transcription.word_timing_issues:
        warnings.append(f"{transcription.word_timing_issues} segment(s) had invalid word timings and use segment-level timing.")
    return EngineResult(
        engine=ENGINE,
        model=transcription.model,
        language=transcription.language,
        language_source=transcription.language_source,
        language_probability=round(transcription.language_probability, 3) if transcription.language_probability is not None else None,
        text=text,
        segments=segments,
        duration=round(transcription.duration, 3),
        word_timestamps=any(s.words for s in segments),
        processing_seconds=round(seconds, 2),
        warnings=warnings,
        settings=transcription.settings,
        script_profile=script_profile(text),
    )


class FasterWhisperTranscriber:
    name = ENGINE

    def transcribe(
        self,
        audio_path,
        language: str | None,
        options: WhisperOptions,
        is_cancelled: Callable[[], bool],
        on_progress: Callable[[float], None] = lambda _p: None,
    ) -> tuple[EngineResult, Transcription | None]:
        """Returns (standardized result, raw transcription for caption building)."""
        started = time.monotonic()
        try:
            transcription = transcriber.transcribe(audio_path, language, on_progress, is_cancelled, options)
        except ProcessingCancelled:
            raise
        except ProcessingError as exc:
            return failed(ENGINE, options.model, exc.code, exc.message, time.monotonic() - started, options.to_dict()), None
        except Exception:  # noqa: BLE001
            logging.getLogger(__name__).exception("Whisper decoding failed for %s", options.model)
            return failed(ENGINE, options.model, "whisper_failed", "Faster-Whisper could not transcribe this audio.",
                          time.monotonic() - started, options.to_dict()), None
        return to_engine_result(transcription, time.monotonic() - started), transcription
