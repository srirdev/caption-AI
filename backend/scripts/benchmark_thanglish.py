import argparse
import json
import sys
import tempfile
import threading
import time
from dataclasses import replace
from pathlib import Path

import psutil

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config
from app.audio import enhance_audio
from app.captions import build_captions
from app.evaluation.metrics import align, evaluate
from app.evaluation.normalize import normalize_tokens
from app.media import extract_audio
from app.local_tools import separate
from app.thanglish import VARIANTS, TAMIL, romanize, transform
from app.transcriber import cached_model_path, gpu_memory, resolve_device, transcriber
from app.transcription_service import TranscriptionOptions, TANGLISH_LATIN_PROMPT


def score(item, text, words):
    reference = item.get("roman_reference", item["reference"])
    reference_tokens = normalize_tokens(romanize(reference))
    hypothesis = normalize_tokens(text)
    english = normalize_tokens(" ".join(item.get("english", [])))
    if not english and TAMIL.search(item["reference"]):
        english = [word for word in normalize_tokens(item["reference"]) if word.isascii() and word.isalpha()]
    hits = sum(kind == "equal" for kind, *_ in align(english, hypothesis))
    aliases = {**VARIANTS, **item.get("aliases", {})}
    def canonical(tokens):
        return " ".join(aliases.get(token, token) for token in tokens)
    measured = evaluate(" ".join(reference_tokens), text, reference_words=item.get("words"), hypothesis_words=words)
    return {**measured.to_dict(), "derived_reference": bool(TAMIL.search(reference)),
            "normalized_wer": evaluate(canonical(reference_tokens), canonical(hypothesis)).wer,
            "english_retention": hits / len(english) if english else None}


def sample(stop, peaks):
    process = psutil.Process()
    while not stop.is_set():
        memory = process.memory_info().rss
        for child in process.children(recursive=True):
            try:
                memory += child.memory_info().rss
            except psutil.Error:
                pass
        peaks["rss_mb"] = max(peaks["rss_mb"], memory / 2**20)
        if resolve_device() == "cuda":
            used = gpu_memory("used")
            if used is not None:
                peaks["device_used_mb"] = max(peaks["device_used_mb"] or 0, used)
        stop.wait(0.2)


def run(item, args, variant, folder):
    model = "large-v3" if variant.startswith("large") else "large-v3-turbo"
    indic = variant.endswith("-xlit")
    if not cached_model_path(model) or (indic and not config.INDICXLIT_PYTHON):
        return {"skipped": "Model or IndicXlit not installed"}
    options = TranscriptionOptions.parse(model=model, correction=variant.endswith("-correct"),
                                         keywords=args.keywords, separate_music=args.music)
    settings = options.whisper_options("mixed-latin")
    if variant == "baseline":
        settings = replace(settings, mixed_base_language="en", initial_prompt=TANGLISH_LATIN_PROMPT, strategy="legacy")
    else:
        settings = replace(settings, strategy=args.strategy, beam_size=args.beam or settings.beam_size,
                           mixed_base_language="ta" if args.strategy in ("tamil", "context") else None,
                           retry=settings.retry or args.retry, chunk_seconds=args.chunk, overlap=args.overlap,
                           condition_on_previous_text=args.condition)
    cancel = threading.Event()
    audio = folder / "input.wav"
    extract_audio(args.manifest.parent / item["file"], audio, cancel)
    if args.music:
        audio = separate(audio, cancel)
    if args.enhance:
        enhanced = folder / "enhanced.wav"
        enhance_audio(audio, enhanced, cancel)
        audio = enhanced
    raw = transcriber.transcribe(audio, "mixed-latin", lambda progress: None, cancel.is_set, settings)
    captions = build_captions(raw.segments, raw.duration)
    warnings = []
    if variant != "baseline":
        if indic or options.correction:
            transcriber.unload()
        warnings = transform(captions, options, folder, cancel, indic)
    text = " ".join(caption["text"] for caption in captions)
    words = [word for caption in captions for word in caption["words"]]
    return {"text": text, "raw": [segment.text for segment in raw.segments], "duration": raw.duration,
            "settings": {**settings.to_dict(), "enhance": args.enhance, "music": args.music,
                         "pad_ms": config.VAD_SPEECH_PAD_MS, "silence_ms": config.VAD_MIN_SILENCE_MS},
            "warnings": warnings, "words": words,
            "metrics": score(item, text, words) if not warnings else None}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--ids", nargs="+")
    parser.add_argument("--variants", nargs="+", default=["baseline", "turbo", "large", "turbo-xlit", "large-xlit"],
                        choices=["baseline", "turbo", "large", "turbo-xlit", "large-xlit", "turbo-correct", "large-correct"])
    parser.add_argument("--beam", type=int, choices=[3, 5, 8])
    parser.add_argument("--strategy", choices=["auto", "segment", "context", "tamil"], default="tamil")
    parser.add_argument("--chunk", type=float, default=9)
    parser.add_argument("--overlap", type=float, default=0)
    parser.add_argument("--condition", action="store_true")
    parser.add_argument("--retry", action="store_true")
    parser.add_argument("--enhance", action="store_true")
    parser.add_argument("--music", action="store_true")
    parser.add_argument("--keywords", default="")
    args = parser.parse_args()
    if not 0 < args.chunk <= 30 or not 0 <= args.overlap <= 2:
        parser.error("Use a chunk length in (0, 30] and an overlap in [0, 2] seconds")
    items = json.loads(args.manifest.read_text(encoding="utf-8"))["items"]
    for variant in args.variants:
        for item in items:
            if args.ids and item["id"] not in args.ids:
                continue
            transcriber.unload()
            stop = threading.Event()
            peaks = {"rss_mb": 0, "device_used_mb": None}
            monitor = threading.Thread(target=sample, args=(stop, peaks), daemon=True)
            monitor.start()
            started = time.monotonic()
            try:
                with tempfile.TemporaryDirectory() as folder:
                    row = run(item, args, variant, Path(folder))
            except Exception as error:
                row = {"error": str(error)}
            finally:
                seconds = time.monotonic() - started
                stop.set()
                monitor.join()
            print(json.dumps({"id": item["id"], "variant": variant, "seconds": seconds,
                              "rtf": seconds / row["duration"] if row.get("duration") else None,
                              **peaks, **row}), flush=True)


if __name__ == "__main__":
    main()
