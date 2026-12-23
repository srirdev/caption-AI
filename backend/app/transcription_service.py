"""Transcription orchestration: options, audio preparation, Faster-Whisper, captions.

Everything runs locally with Faster-Whisper; no audio leaves the machine.
"""

import logging
import re
import threading
import time
import unicodedata
from collections import Counter
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable

import psutil

from . import config
from . import inspector as final_inspector
from .audio import analyze_audio, enhance_audio
from .captions import build_captions
from .engines import FasterWhisperTranscriber
from .errors import ProcessingCancelled, ProcessingError
from .languages import MIXED, MIXED_LATIN, MIXED_MODES, language_name
from .media import extract_audio, run_ffmpeg
from .transcriber import WhisperOptions, cached_model_path, resolve_device, gpu_memory, transcriber, has_letter_loop
from .thanglish import transform
from .local_tools import separate
from .reviews import apply_opening, opening_for, opening_comparison
from .phrase_check import check_phrases, english_phrases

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
    inspector: bool = True

    @staticmethod
    def parse(model=None, vad=None, word_timestamps=None, enhance=None, keywords=None,
              profile="auto", conversational=True, correction=False, separate_music=False, spellings="",
              reviewed=True, inspector=True) -> "TranscriptionOptions":
        if profile not in ("auto", "fast", "high"):
            raise ProcessingError("invalid_profile", "Use auto, fast or high.")
        if len(spellings) > 500 or any(not re.fullmatch(r"[\u0b80-\u0bff]+=[a-zA-Z]+(?: [a-zA-Z]+)*", pair.strip())
                                       for pair in spellings.split(",") if pair.strip()):
            raise ProcessingError("invalid_spelling", "Use comma-separated Tamil=Roman spellings, e.g. நான்=Na.")
        opts = TranscriptionOptions(
            profile=profile, conversational=conversational, correction=correction,
            separate_music=separate_music, spellings=spellings, reviewed=reviewed, inspector=inspector,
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
                "reviewed": self.reviewed, "inspector": self.inspector}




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
        "inspector_available": final_inspector.available(),
        "downloaded": {name: cached_model_path(name) is not None for name in config.WHISPER_MODELS},
        "defaults": TranscriptionOptions().to_dict(),
    }


def prompt_echo(caption, prompt):
    """Reject compressed, low-confidence verbatim copies of the conditioning prompt."""
    text = " ".join(caption["text"].split()).casefold()
    count = len(text.split())
    if count < 5 or count <= 8 * (caption["end"] - caption["start"]):
        return False
    probabilities = [w["probability"] for w in caption["words"] if w.get("probability") is not None]
    return (len(probabilities) >= 3 and sum(probabilities) / len(probabilities) < 0.4
            and text in " ".join((prompt or "").split()).casefold())


_WORD = re.compile(r"""(\s*["'“‘(]*)([a-zA-Z0-9\u0b80-\u0bff]+)([.,!?…:;”’"')]*\s*)""")


def _agreed_word(tracks, positions, start, end, *, merge=False, following=None, invalid=False):
    votes = []
    strong = 0
    for i, track in enumerate(tracks):
        while positions[i] < len(track) and track[positions[i]].end <= start:
            positions[i] += 1
        for j in range(positions[i], len(track)):
            other = track[j]
            if other.start >= end:
                break
            overlap = min(end, other.end) - max(start, other.start)
            span = max(end, other.end) - min(start, other.start)
            confidence = other.probability or 0
            if overlap >= (0.5 if merge else 0.6) * span:
                match = _WORD.fullmatch(other.text)
                reliable = confidence >= 0.75 and (not merge or overlap >= 0.8 * span)
                corroborated = False
                if merge and following and j + 1 < len(track) and confidence >= 0.4:
                    neighbor = _WORD.fullmatch(track[j+1].text)
                    corroborated = (neighbor and neighbor[2].casefold() == following[2].casefold()
                                    and abs(track[j+1].start - end) <= 0.2)
                if match and (reliable or corroborated or (invalid and confidence >= 0.7)):
                    votes.append(match[2])
                    strong += int(reliable)
                break
    if strong and len(votes) == 2 and votes[0].casefold() == votes[1].casefold():
        return votes[0]
    return None


def correct_by_agreement(selected, alternatives):
    """Replace uncertain words only when both other decodes agree at the same time."""
    tracks = [[w for segment in t.segments for w in segment.words] for t in alternatives]
    if len(tracks) != 2:
        return 0
    positions = [0, 0]
    corrected = 0
    for segment in selected.segments:
        previous_count = corrected
        kept = []
        for index, word in enumerate(segment.words):
            previous = kept[-1] if kept else None
            kept.append(word)
            invalid = any(unicodedata.category(char) == "Cn" for char in word.text)
            if not invalid and (word.probability is None or word.probability >= 0.55):
                continue
            original = _WORD.fullmatch(word.text)
            if not original or word.start >= word.end:
                continue
            # Recover a split English word only with matching prefix and tight timing.
            if (previous and previous.probability is not None and previous.end - previous.start > 0
                    and 0 <= word.start - previous.end <= 0.05 and original[1].isspace()
                    and original[2].isascii() and original[2].isalpha()
                    and re.fullmatch(r"\s*[A-Za-z]{4,}", previous.text)):
                prefix = previous.text.strip()
                following = (_WORD.fullmatch(segment.words[index+1].text)
                             if index + 1 < len(segment.words) else None)
                merged = _agreed_word(tracks, positions, previous.start, word.end,
                                      merge=True, following=following)
                if (merged and merged.isascii() and merged.isalpha() and len(merged) > len(prefix)
                        and merged.casefold().startswith(prefix.casefold())):
                    previous.text = previous.text.removesuffix(prefix) + merged + original[3]
                    previous.end = word.end
                    previous.probability = None
                    kept.pop()
                    corrected += 1
                    continue
            vote = _agreed_word(tracks, positions, word.start, word.end, invalid=invalid)
            if vote and vote.casefold() != original[2].casefold():
                word.text = original[1] + vote + original[3]
                word.probability = None
                corrected += 1
        if corrected != previous_count:
            segment.words = kept
            segment.text = "".join(w.text for w in kept).strip()
    return corrected


def select_pass(passes, keywords=""):
    """Prefer confident words supported by other passes, penalizing missed speech."""
    # Count a name even when Whisper attached a Tamil case ending to it.
    counts = [Counter(re.findall(r"[a-z0-9]+|[\u0b80-\u0bff]+", result.text.casefold()))
              for _, result, _ in passes]
    coverage = [sum(s.end - s.start for s in transcript.segments) for _, _, transcript in passes]
    longest = max(coverage) or 1
    terms = set(re.findall(r"[a-z]{3,}|[\u0b80-\u0bff]+", keywords.casefold()))
    scores = []
    for i, (_, _, transcript) in enumerate(passes):
        probs = [w.probability for s in transcript.segments for w in s.words if w.probability is not None]
        confidence = sum(probs) / len(probs) if probs else 0
        agreement = sum(2 * sum((counts[i] & other).values()) / max(1, counts[i].total() + other.total())
                        for j, other in enumerate(counts) if j != i) / max(1, len(counts) - 1)
        vocabulary = len(terms.intersection(counts[i])) / max(1, len(terms))
        penalty = 0.35 if has_letter_loop(passes[i][1].text) else 0
        scores.append(confidence + 0.35 * agreement + 0.45 * coverage[i] / longest + 0.25 * vocabulary - penalty)
    return passes[max(range(len(scores)), key=scores.__getitem__)]



def prepare_audio(work_dir: Path, video_path: Path, enhance: bool, cancel: threading.Event, music=False) -> tuple[Path, dict]:
    """Extracts the original audio (timing reference) and, optionally, an enhanced copy for Whisper."""
    original = work_dir / "audio.wav"
    extract_audio(video_path, original, cancel)
    # Job cleanup owns temporary uploads. Direct callers may pass their only copy.
    quality = analyze_audio(original).to_dict()
    if music and not config.DEMUCS_PYTHON:
        quality["warnings"].append("Music separation unavailable. Using original audio.")
    elif music:
        try:
            original = separate(original, cancel)
        except ProcessingError as error:
            quality["warnings"].append(f"Using original audio. {error.message}")
    if enhance:
        enhanced = work_dir / "audio.enhanced.wav"
        enhance_audio(original, enhanced, cancel)
        original = enhanced
    return original, quality


def tempo_audio(original, speed, cancel):
    if speed == 1:
        return original
    slowed = original.parent / "audio.slow.wav"
    code, _ = run_ffmpeg(
        ["-loglevel", "error", "-y", "-i", str(original), "-af", f"atempo={speed}",
         "-c:a", "pcm_s16le", str(slowed)],
        cancel, "audio_tempo_failed", "Slowing audio took too long.",
    )
    if code:
        raise ProcessingError("audio_tempo_failed", "Could not slow audio for transcription.", 500)
    return slowed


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
    if isinstance(review, dict) and isinstance(review.get("keywords"), str):
        options = replace(options, keywords=_keywords(f"{options.keywords}, {review['keywords']}"))
    if isinstance(review, dict) and isinstance(review.get("spellings"), str):
        # Explicit user spellings take priority over local vocabulary for this file.
        spellings = ",".join(filter(None, (review["spellings"], options.spellings)))
        options = replace(options, spellings=spellings)
    settings = options.whisper_options(language)
    speeds = (1, 0.75, 0.5) if options.profile == "high" and language in MIXED_MODES else (0.5,)
    if (review or len(speeds) > 1) and not settings.word_timestamps:
        settings = replace(settings, word_timestamps=True)
    label = f"{settings.model} · {resolve_device().upper()}"

    passes = []
    phrases = english_phrases(options.keywords) if language == MIXED_LATIN and len(speeds) > 1 else []
    steps = len(speeds) + int(bool(phrases))
    for index, speed in enumerate(speeds):
        if cancel.is_set():
            raise ProcessingCancelled()
        job.detail = f"{label} - {speed}x ({index + 1}/{steps})"

        def progress(value, step=index):
            job.progress = (step + value) / steps

        result, transcription = FasterWhisperTranscriber().transcribe(
            tempo_audio(audio, speed, cancel), language, settings, cancel.is_set, on_progress=progress,
        )
        if result.status != "ok":
            raise ProcessingError(result.error["code"], result.error["message"], 500)
        if cancel.is_set():
            raise ProcessingCancelled()
        for segment in transcription.segments:
            for item in (segment, *segment.words):
                item.start *= speed
                item.end *= speed
        passes.append((speed, result, transcription))

    speed, result, transcription = select_pass(passes, options.keywords)
    alternatives = [t for _, _, t in passes if t is not transcription]
    corrected = correct_by_agreement(transcription, alternatives)
    english_checked = False
    if phrases:
        job.detail = f"{label} - Checking English names ({steps}/{steps})"
        english_options = replace(options.whisper_options("en"), beam_size=5, word_timestamps=True)
        english_result, english = FasterWhisperTranscriber().transcribe(
            audio, "en", english_options, cancel.is_set, on_progress=lambda value: progress(value, len(speeds)),
        )
        if cancel.is_set():
            raise ProcessingCancelled()
        if english_result.status == "ok":
            alternatives.append(english)
            english_checked = True
        else:
            result.warnings.append("English name check unavailable. Kept the mixed-language passes.")
    set_status("generating_captions", 1.0)
    duration = video_duration or quality["duration"]
    captions = build_captions(transcription.segments, duration)
    if settings.initial_prompt:
        clean = [c for c in captions if not prompt_echo(c, settings.initial_prompt)]
        if len(clean) < len(captions):
            result.warnings.append("Removed likely copies of the transcription prompt. Check the ending.")
            captions = clean
    phrase_count = 0
    comparison = None
    inspection = None
    if language == MIXED_LATIN:
        if phrases:
            phrase_count = check_phrases(captions, alternatives, phrases, options.spellings, options.conversational)
        if options.correction or config.INDICXLIT_PYTHON:
            transcriber.unload()
        result.warnings.extend(transform(captions, options, job.work_dir, cancel))
        if review:
            reviewed_captions = apply_opening(captions, review, duration)
            comparison = opening_comparison(captions, review)
            captions = reviewed_captions
            result.warnings.append(f"Reviewed opening through {review['through']:g}s. Word times in this section are estimated.")
        if options.inspector and options.profile == "high":
            job.detail = "Checking Thanglish captions with Qwen3"
            inspection = final_inspector.inspect_captions(captions, options, job.work_dir, cancel, alternatives[:2])
            if inspection["status"] in {"unavailable", "incomplete"}:
                result.warnings.append("Qwen3 inspection incomplete. Unchecked words kept their original spelling.")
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
        "decoding": {**settings.to_dict(), "speeds": speeds, "selected_speed": speed,
                     "consensus_corrections": corrected, "english_checked": english_checked,
                     "phrase_corrections": phrase_count, "opening_comparison": comparison, "inspector": inspection},
        "processing_seconds": round(time.monotonic() - started, 2),
        "device": resolve_device(),
        "audio_quality": quality,
        "warnings": list(quality["warnings"]) + list(result.warnings),
        "captions": captions,
    }
