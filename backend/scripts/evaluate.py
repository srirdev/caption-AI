"""Benchmarks transcription configurations against reference transcripts.

Each dataset item is extracted to 16 kHz mono WAV once (the same pipeline the
app uses), then every configuration and engine transcribes that identical
audio. Metrics are corpus-level per category: total errors / total reference
words (WER) or characters (CER). Items without a reference are skipped – a
reference is never invented.

Usage (from backend/):
  python scripts/evaluate.py --manifest evaluation/dataset/synthetic/manifest.json --configs all
Outputs evaluation/reports/<name>.json and .md
"""

import argparse
import json
import sys
import tempfile
import threading
import time
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.audio import analyze_audio, enhance_audio  # noqa: E402
from app.engines import FasterWhisperTranscriber  # noqa: E402
from app.evaluation.metrics import evaluate  # noqa: E402
from app.media import extract_audio  # noqa: E402
from app.transcriber import WhisperOptions  # noqa: E402

from app.transcription_service import TANGLISH_PROMPT  # noqa: E402

# name -> (model, language mode, condition_on_previous_text, enhance, prompt)
# language mode: "auto" (restricted auto-detect, the app default), "explicit" (the item's
# language; Tanglish -> Tamil), "mixed" (per-segment detection for code-switching).
CONFIGS = {
    "small-auto": ("small", "auto", False, False, None),  # current production configuration
    "small-auto-cond": ("small", "auto", True, False, None),
    "small-auto-enhanced": ("small", "auto", False, True, None),
    "small-explicit": ("small", "explicit", False, False, None),
    "small-mixed": ("small", "mixed", False, False, None),
    "small-explicit-prompt": ("small", "explicit", False, False, TANGLISH_PROMPT),
    "medium-auto": ("medium", "auto", False, False, None),
    "medium-auto-cond": ("medium", "auto", True, False, None),
    "medium-auto-enhanced": ("medium", "auto", False, True, None),
    "medium-explicit": ("medium", "explicit", False, False, None),
    "medium-mixed": ("medium", "mixed", False, False, None),
    "medium-explicit-prompt": ("medium", "explicit", False, False, TANGLISH_PROMPT),
}


def language_for(mode: str, item_language: str) -> str | None:
    if mode == "auto":
        return None
    if mode == "mixed":
        return "mixed"
    return "ta" if item_language == "mixed" else item_language


def aggregate(rows: list[dict]) -> dict:
    by_cat = defaultdict(list)
    for r in rows:
        by_cat[r["category"]].append(r)
        by_cat["ALL (excl. long)" if r["category"] != "long" else "long"].append(r)
    out = {}
    for cat, items in by_cat.items():
        ok = [r for r in items if r["status"] == "ok" and r.get("evaluation")]
        def total(unit, key):
            return sum(r["evaluation"][unit][key] for r in ok)
        ref_w, ref_c = total("words", "reference_length"), total("characters", "reference_length")
        err_w = total("words", "substitutions") + total("words", "deletions") + total("words", "insertions")
        err_c = total("characters", "substitutions") + total("characters", "deletions") + total("characters", "insertions")
        audio = sum(r["duration"] for r in ok) or 1
        out[cat] = {
            "items": len(items),
            "failed": len(items) - len(ok),
            "failure_rate": round((len(items) - len(ok)) / len(items), 3),
            "wer": round(err_w / ref_w, 4) if ref_w else None,
            "cer": round(err_c / ref_c, 4) if ref_c else None,
            "substitutions": total("words", "substitutions"),
            "deletions": total("words", "deletions"),
            "insertions": total("words", "insertions"),
            "missing_words": sum(len(r["evaluation"]["missing_words"]) for r in ok),
            "language_errors": sum(1 for r in ok if r["evaluation"]["language_error"]),
            "processing_seconds": round(sum(r["seconds"] for r in ok), 1),
            "real_time_factor": round(sum(r["seconds"] for r in ok) / audio, 3),
        }
    return out


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", required=True, action="append")
    parser.add_argument("--configs", default="small-auto", help="comma list or 'all'")
    parser.add_argument("--include-long", action="store_true")
    parser.add_argument("--name", default=None)
    args = parser.parse_args()

    items = []
    for m in args.manifest:
        path = Path(m)
        data = json.loads(path.read_text(encoding="utf-8"))
        for item in data["items"]:
            if item["category"] == "long" and not args.include_long:
                continue
            if not (item.get("reference") or "").strip():
                print(f"skip {item['id']}: no reference transcript (accuracy unavailable)")
                continue
            items.append({**item, "path": path.parent / item["file"], "synthetic": data.get("synthetic", item.get("synthetic", False))})

    names = list(CONFIGS) if args.configs == "all" else [c.strip() for c in args.configs.split(",") if c.strip()]
    names.sort(key=lambda n: CONFIGS[n][0] != "small")  # group by model: load each model once
    report = {"created": time.strftime("%Y-%m-%d %H:%M"), "items": len(items),
              "synthetic": all(i["synthetic"] for i in items), "machine": "CPU int8", "runs": {}}
    whisper = FasterWhisperTranscriber()
    cancel = threading.Event()

    with tempfile.TemporaryDirectory(prefix="cc-eval-") as td:
        tmp = Path(td)
        prepared = {}
        for item in items:
            wav = tmp / f"{item['id']}.wav"
            extract_audio(item["path"], wav, cancel)
            prepared[item["id"]] = {"original": wav, "quality": analyze_audio(wav).to_dict()}

        def run_rows(label, transcribe):
            rows = []
            for item in items:
                result = transcribe(item)
                row = {"id": item["id"], "category": item["category"], "language": item["language"],
                       "duration": item.get("duration") or prepared[item["id"]]["quality"]["duration"],
                       "status": result.status, "seconds": result.processing_seconds, "text": result.text,
                       "detected_language": result.language, "error": result.error, "warnings": result.warnings}
                if result.status == "ok":
                    row["evaluation"] = evaluate(
                        item["reference"], result.text, expected_language=item["language"], reported_language=result.language
                    ).to_dict()
                rows.append(row)
                wer = row.get("evaluation", {}).get("wer")
                print(f"  [{label}] {item['id']:22s} {result.status:6s} WER={wer if wer is not None else '-':<7} {result.processing_seconds:6.1f}s", flush=True)
            return rows

        for name in names:
            model, mode, cond, enhance, prompt = CONFIGS[name]
            print(f"== {name}", flush=True)

            def whisper_run(item, model=model, mode=mode, cond=cond, enhance=enhance, prompt=prompt):
                audio = prepared[item["id"]]["original"]
                if enhance:
                    enh = tmp / f"{item['id']}.enh.wav"
                    if not enh.exists():
                        enhance_audio(audio, enh, cancel)
                    audio = enh
                options = WhisperOptions(model=model, condition_on_previous_text=cond, initial_prompt=prompt)
                result, _ = whisper.transcribe(audio, language_for(mode, item["language"]), options, lambda: False)
                return result

            rows = run_rows(name, whisper_run)
            report["runs"][name] = {"engine": "faster-whisper", "model": model, "language_mode": mode,
                                    "condition_on_previous_text": cond, "enhanced": enhance, "prompt": bool(prompt),
                                    "summary": aggregate(rows), "items": rows}

    out_dir = Path(__file__).resolve().parent.parent / "evaluation" / "reports"
    out_dir.mkdir(parents=True, exist_ok=True)
    name = args.name or time.strftime("report-%Y%m%d-%H%M")
    (out_dir / f"{name}.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")

    cats = ["english", "tamil", "tanglish", "noisy", "ALL (excl. long)", "long"]
    lines = [f"# Transcription benchmark – {report['created']}", "",
             f"Items: {report['items']} · {'SYNTHETIC (TTS) audio – absolute numbers are optimistic' if report['synthetic'] else 'real recordings'}",
             "", "Corpus-level WER / CER per category (lower is better). RTF = processing time ÷ audio length.", "",
             "| Run | " + " | ".join(c for c in cats if any(c in r["summary"] for r in report["runs"].values())) + " | RTF | Failures |",
             "|---|" + "---|" * (sum(1 for c in cats if any(c in r["summary"] for r in report["runs"].values())) + 2)]
    for run_name, run in report["runs"].items():
        s = run["summary"]
        cells = []
        for c in cats:
            if not any(c in r["summary"] for r in report["runs"].values()):
                continue
            v = s.get(c)
            cells.append(f"{v['wer'] * 100:.1f}% / {v['cer'] * 100:.1f}%" if v and v["wer"] is not None else "–")
        allv = s.get("ALL (excl. long)") or s.get("long") or {}
        lines.append(f"| {run_name} | " + " | ".join(cells) + f" | {allv.get('real_time_factor', '–')} | {sum(v['failed'] for k, v in s.items() if k != 'ALL (excl. long)')} |")
    (out_dir / f"{name}.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    print(f"\nreport: {out_dir / name}.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
