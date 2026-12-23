# CaptionCraft AI 0.5.0 — local Thanglish

## High Accuracy

### Local final inspection

High Accuracy Thanglish jobs enable **Qwen3 final inspection** by default. Install its CPU runtime and 2.5 GB quantized weights once from the project root with `backend\.venv\Scripts\python.exe backend\scripts\install_inspector.py`. The installer verifies the GGUF file against the published SHA-256. The model and runtime live under `backend/models`. Caption inspection runs offline in a separate process after Whisper releases memory. The existing local text server option is independent.

Qwen3 checks the text of each generated line individually, even without English vocabulary or word timings. It flags likely garbled phrases for playback. It cannot hear the audio, detect every omission, or certify accuracy. Saved reviewed lines are excluded. The editor reports lines checked, lines flagged and words changed. A warning indicates incomplete or unavailable inspection.

Spelling changes require recognition confidence below 0.55 and one close vocabulary match or a similar, time-aligned alternative. Qwen3 sees adjacent lines and chooses between the two spellings. It cannot generate replacement sentences. The inspector preserves word timing and skips custom spellings and estimated timings for changes. Changed words include `before_inspection` and are flagged for audio review.

In Thanglish mode, comma-separated English vocabulary (one to five words and at least five letters per entry) also enables an English pass at normal speed. This adds CPU time. The English pass supplies evidence for names at matching times. It cannot replace the mixed transcript. A repeated Tamil word followed by a name may also resolve a low-confidence English mishearing. The original recognized text stays available in the caption data.

Use **Check audio** to jump between captions with uncertain or automatically changed words. These flags depend on word timings. Listen to the entire clip before publishing, since confident mistakes and missing speech can go unflagged. After editing one Tamil word's Roman spelling, choose **Remember** to save the mapping for future Thanglish jobs in this browser. Remove or change mappings in Settings under Custom spellings.

For a file with a local review, expand the word error rate in the editor to compare generated and reviewed opening text. The score covers only the reviewed interval before inserting the saved lines. Local vocabulary and spelling hints can influence the result. Word error rate counts substitutions, insertions and deletions divided by the reference word count, ignoring capitalization and punctuation. Disable reviewed openings for independent tests.

The editor starts in Romanized Tamil + English. New settings use High Accuracy, noise reduction and vocal separation. Existing saved preferences still apply. The preview starts muted at 0.5× and returns to normal speed when captions arrive.

For mixed speech, High Accuracy runs Large-v3 at 1×, 0.75× and 0.5×. It restores timestamps to source time before comparing word confidence, vocabulary, agreement and speech coverage. English names with attached Tamil endings and Tamil keywords count toward vocabulary coverage. The editor reports the selected speed and number of corrections.

Votes ignore case and surrounding punctuation. The selected timeline keeps its punctuation. A word below 0.55 confidence can change if both other passes agree with at least 0.75 confidence and overlap the same time by at least 60% of their combined span. For unassigned Unicode characters, one vote can be as low as 0.70 regardless of the original confidence.

Two adjacent English words can merge if the second is uncertain and both other passes recognize a single word starting with the first word (at least four letters). One vote needs 80% overlap and 0.75 confidence. The other can fall to 50% overlap and 0.40 confidence if the next word also matches within 0.2 seconds of the end. The merged word uses the combined interval. These thresholds are heuristics. This works offline without a text server. The optional local text model is a separate spelling check.

Three passes can take many minutes on CPU. Fast and Auto still process one half-speed copy. Turning off word timing hides the word output while High Accuracy can still use it internally. If Demucs is unavailable the job continues with a warning.

For a local review, optional `keywords` and `spellings` strings in the review JSON supply file-specific vocabulary. Explicit spellings in Settings win. A Tamil word may expand into several space-separated Roman words with estimated times. Disable reviewed openings for an independent transcription test. Compare against a manually checked transcript before drawing conclusions about accuracy.

## Run on Windows

From the project root, use two PowerShell terminals. Skip venv creation if the existing environment is usable.

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

```powershell
npm ci
npm run dev
```

Open the Vite URL. Choose Settings → Accuracy profile, then upload media and choose **Thanglish · Romanized Tamil + English**. Audio-only WAV/FLAC/MP3/M4A needs browser playback support and exports timed JSON, not a rendered video. MP4/MOV/WebM keep the existing editor, AI text and render path. Run only one backend worker to keep a single ASR model resident. The first use downloads the selected weights to `backend/models`; provision them in advance for offline use. No paid ASR or remote inference is required. Existing creative-text configuration is independent.

## What changed

The old `mixed-latin` forced English plus a Romanized example. It could mishear Tamil as English, and did not enforce Roman output. `mixed` was already Tamil-prompted despite a stale per-segment comment. The editor's manual script switch was display-only. Auto was a fixed model, and language detection could run VAD again. No spelling layer can restore speech Whisper missed.

FFmpeg extracts mono 16 kHz PCM. Optional isolated Demucs runs before optional high-pass, wavelet denoising and volume leveling. Silero supplies pause-aligned speech spans. Default 9 s grouping, 15 s hard region, 250 ms silence, 200 ms padding, beam 5, temperature 0, repetition penalty 1.1 and no previous-text conditioning remain. Auto language detection samples planned speech. Whisper uses `transcribe`, not translation. Mixed modes default to Tamil with a style example; vocabulary is a hint. Only `mixed-latin` runs automatic Romanization after caption grouping.

- Auto respects an explicit model; otherwise it uses the configured preference (default Turbo), with conservative Small selection below 10 GiB installed RAM, 2 GiB available or 3 GiB reported VRAM. An automatic Large preference can fall back to Turbo below 6 GiB available RAM or 5 GiB VRAM. These are heuristics, not minimum requirements. GPU memory uses `nvidia-smi` device 0 if available.
- Fast selects `large-v3-turbo`; High Accuracy selects `large-v3`, beam 8, no silent downgrade. High mixed speech can re-decode one suspect chunk using the same model, alternative language/prompt and temperature fallback. Signals: log probability, word confidence, no-speech probability, compression and weak loops. A replacement needs a score margin and comparable time/word coverage. Repetition alone is not deleted. This is heuristic, not calibrated confidence.
- CPU INT8: start with Small on 8 GB, Turbo on 16 GB. Medium is available manually. Large can be slow or exceed available memory. Compatible NVIDIA CUDA uses INT8/FP16 or FP16; install CUDA/cuBLAS and cuDNN compatible with the installed CTranslate2 (typically CUDA 12, cuDNN 9). No GPU was tested. Reported model download sizes are approximate, not runtime memory.
- Numeric timings stay absolute. A single recognized `officeக்கு` becomes `office ku`; the two output words split the same interval equally and carry `estimated=true`, caption-local `source_index`, source text, times and probability. A segment without usable timing stays untimed. Captions keep `original_text` for audit; render `text`, not this field. Example conversion (not an ASR measurement): `நான் tomorrow officeக்கு வருவேன்` → `Na tomorrow office ku varuven`.

## Configuration and licenses

Copy selected settings from [backend/.env.example](backend/.env.example) into `backend/.env` and restart. All settings below use the `CAPTIONCRAFT_` prefix. `PRELOAD_MODEL=false` is now default. `WHISPER_DEVICE=auto|cpu|cuda`, `WHISPER_MODEL=small|medium|large-v3-turbo|large-v3`, `MIXED_STRATEGY=tamil|auto|segment|context` (per-chunk automatic, multilingual per segment, or strong English detection with Tamil fallback). Set `MIXED_PROMPT` to experiment; an empty value disables the example. `POST /api/transcribe` retains existing multipart fields and adds `profile=auto|fast|high`, `conversational`, `spellings` (e.g. `நான்=Na,எனக்கு=Enaku`), `separate_music`, `correction`. Defaults are automatic, conversational on, other add-ons off. Fixed profiles override the model field. `GET /api/transcription/options` reports cache and hardware. Download status is stage-based, not byte progress.

- [Systran Small](https://huggingface.co/Systran/faster-whisper-small), [Medium](https://huggingface.co/Systran/faster-whisper-medium), [Large v3](https://huggingface.co/Systran/faster-whisper-large-v3) and [Mobius Turbo](https://huggingface.co/mobiuslabsgmbh/faster-whisper-large-v3-turbo) list MIT. [OpenAI Large v3](https://huggingface.co/openai/whisper-large-v3) lists Apache-2.0. Preserve applicable notices and check the exact redistributed revisions.
- [IndicXlit](https://github.com/AI4Bharat/IndicXlit) code and weights are MIT. Optional [Python package 1.1.3](https://pypi.org/project/ai4bharat-transliteration/1.1.3/) depends on legacy Fairseq, Urduhack and other packages. Use a **separate** compatible environment (try Python 3.10, `python -m pip install "pip<24.1"`, then `python -m pip install ai4bharat-transliteration==1.1.3`). Do not install into the application venv. Provision [Indic-to-Roman v1.0](https://github.com/AI4Bharat/IndicXlit/releases/download/v1.0/indicxlit-indic-en-v1.0.zip) by initializing `XlitEngine(src_script_type="indic", rescore=False)` in that environment before offline use. Set `INDICXLIT_PYTHON` to its executable. The worker calls `translit_word(word, lang_code="ta", topk=1)` once per unique Tamil span per job. English bypasses it. Missing candidates use cached rules; worker failure warns and falls back. The language argument is extensible; Hindi, Malayalam, Telugu and Kannada need their own script detection, normalization and evaluation before enabling. No neural transliteration accuracy is claimed.
- Optional [Demucs](https://github.com/facebookresearch/demucs) code is MIT. Use a separate environment with compatible Torch/Torchaudio and `python -m pip install demucs==4.0.1`; set `DEMUCS_PYTHON` and provision `htdemucs` before offline use. Check the specific weight distribution terms before commercial shipping; repository license alone is not weight clearance. Neither optional worker was exercised with weights here.
- Optional correction: `AI_BASE_URL=http://127.0.0.1:11434/v1`, `AI_TEXT_MODEL=qwen2.5:1.5b` or equivalent local LM Studio/llama.cpp model. [Qwen2.5 1.5B Instruct](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct) lists Apache-2.0; verify your actual artifact. HTTP loopback only, no redirects; use a local model, not a forwarding proxy. Only approved spelling variants on Tamil-derived words can change. Failed requests retain the original Romanization. No LLM was run.
- [IndicConformer 600M multilingual](https://huggingface.co/ai4bharat/indic-conformer-600m-multilingual) lists MIT and ONNX, gated access. No validated word-alignment adapter or Tamil-English comparison here. [Indic-Seamless](https://huggingface.co/ai4bharat/indic-seamless) lists Tamil and English but CC-BY-NC-4.0, unsuitable for this commercial target. Newer Bhili-specific models are not Tamil candidates. No alternative ASR was substituted. CPU, memory, code-switching, word timing and English retention for these engines remain unmeasured.

## Reviewed openings

For Thanglish jobs only, Settings → Reviewed openings checks the exact uploaded bytes against local, Git-ignored `backend/reviews/<lowercase SHA-256>.json` files. No match means normal recognition. Turn it off or send `reviewed=false` to compare raw automatic captions. The benchmark does not apply reviews. Re-encoding the video changes its fingerprint. The app never writes a review automatically.

Example: `{"through":2.0,"lines":[{"text":"Hello bro!","times":[0.2,0.6,1.8]}]}`. Supply one absolute start per whitespace word and one final end per line in seconds. This replaces **every cue** before the cutoff, including any unlisted interjections. The remaining ASR words keep their timings, clipped at the cutoff if necessary. Reviewed lines are labeled separately and use estimated word times without AI confidence. Keep only approved lines in these private files, not in the shared spelling dictionary.

## Benchmark and tests

From `backend`:

```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests
.\.venv\Scripts\python.exe scripts/benchmark_thanglish.py evaluation/dataset/synthetic/manifest.json --ids tg_03_office tg_04_fast tg_05_tech
.\.venv\Scripts\python.exe scripts/benchmark_thanglish.py evaluation/dataset/real/manifest.json --variants turbo large turbo-xlit large-xlit turbo-correct --strategy context --beam 8 --retry
```

One JSON row per clip and variant. Missing ASR cache or unconfigured IndicXlit is skipped. `baseline` reproduces the old Turbo English prompt with the shared current timing code, not an archived binary. Other controls: `--chunk`, `--overlap` (experimental midpoint ownership), `--condition`, `--keywords`, `--enhance`, `--music`. Conditioning applies within Whisper windows, not across independently decoded chunks. Use `CAPTIONCRAFT_ACCENT_SAMPLE` for a regional recording VAD test. Run `npm run build` from the root; no frontend test runner is configured.

Manual manifest example (replace illustrative data with verified text and timings):

```json
{"items":[{"id":"reel","file":"reel.wav","reference":"Na tomorrow office ku varuven","english":["tomorrow","office"],"aliases":{"varuvaen":"varuven"},"words":[{"text":"Na","start":0.1,"end":0.3}]}]}
```

For mixed-script references supply `roman_reference` to avoid rule-derived targets. WER/CER ignore case and punctuation. Normalized WER also folds spelling variants. English retention counts aligned English tokens in order; use explicit English annotations for Roman references. Deletions and insertions are missing/extra tokens, not proof of hallucination. Timing deviation requires matched manually timed words. Peak RSS samples the process tree; GPU usage is device-wide, not attributable to one job. Wall times include extraction, model load, scoring and local overhead.

### Measured CPU INT8 smoke test, 2026-12-16

No 42-second reel or verified Roman references were found. These are single runs on synthetic speech, **using the same rules to derive reference spellings as the new output**. This favors the new spelling convention; do not treat it as independent ASR accuracy. No timestamp error reference, GPU, Large v3, IndicXlit, correction or separation measurements were available.

| Clip / variant | WER | CER | English retained | Seconds | RTF | Peak RSS MiB |
|---|---:|---:|---:|---:|---:|---:|
| Office / baseline | 70% | 29.58% | 50% | 18.44 | 3.43 | 1814 |
| Office / Turbo | 30% | 22.54% | 50% | 13.45 | 2.51 | 1867 |
| Fast speech / baseline | 78.57% | 34.88% | 16.67% | 9.92 | 1.94 | 1623 |
| Fast speech / Turbo | 78.57% | 36.05% | 16.67% | 11.36 | 2.23 | 1822 |
| Technical / baseline | 50% | 30.12% | 50% | 9.41 | 1.64 | 1657 |
| Technical / Turbo | 50% | 28.92% | 50% | 14.41 | 2.50 | 1726 |

Office baseline: `Kooppooradukku munnaadi, non-meeting notes yellaam repair pannnittheen.` New: `koop poradhukku munnaadi, Na meeting notes ellaam tarabeya pannitten.` Both missed Office and prepare. Normalized WER was 70% vs 30%. Tamil, automatic, segment and context decoding gave the same new text on this clip. With 800 ms padding, beam 3, beam 8 with retry enabled, and beam 5 with 14 s grouping/0.3 s overlap/conditioning yielded identical WERs (30% office, 78.57% fast). These short examples do not test long-range context. Next: collect consented speaker-disjoint real reels, including regional accents, fast speech and music, hand-align English spans and compare Large v3 before promoting any experimental setting.

## Separate training workflow

Use a separate environment with `pip install -r training/requirements.txt`, a locally provisioned Transformers Large v3 directory (not CTranslate2), and enough GPU memory for full-precision weights and activations. This is not an 8 GB inference task. Use JSONL, one verified clip per line: `{"audio":"audio_001.wav","speaker":"speaker_01","text":"Na tomorrow office ku varuven"}`. Require at least two speakers, mono 16 kHz PCM16 clips up to 30 s. Keep data under the ignored real-data directory. Run only deliberately, from `backend`:

```powershell
python training/lora.py prepare training/runs/demo --manifest evaluation/dataset/real/train.jsonl
python training/lora.py train training/runs/demo --base D:/models/whisper-large-v3 --epochs 3 --rank 16 --lr 0.0001
python training/lora.py evaluate training/runs/demo --base D:/models/whisper-large-v3 --checkpoint training/runs/demo/epoch-1
python training/lora.py export training/runs/demo --base D:/models/whisper-large-v3 --checkpoint training/runs/demo/epoch-1
```

Preparation validates WAVs, normalizes whitespace and NFC, and holds out speakers with seed 42. Epoch folders contain adapters and run settings. Training with `--checkpoint` warm-starts weights, not optimizer state. Evaluate held-out WER/CER, then export the chosen adapter to `merged` and `ct2` inside that checkpoint. Test with Faster-Whisper using the local directory before deployment; it is not auto-registered. Only preparation was smoke-tested. No training, model or dataset downloads were started.

## Change inventory

- Runtime: `backend/app/{config,languages,main,transcriber,transcription_service,engines/whisper_engine}.py`, `backend/.env.example`, `backend/requirements.txt`. New: `backend/app/{local_tools,thanglish,xlit_worker}.py`.
- UI: `src/components/VideoUploader.jsx`, `src/components/captions/{AccuracySettings,LanguageSelect}.jsx`, `src/hooks/{useServiceStatus,useTranscription,useVideoUpload}.js`, `src/pages/Editor.jsx`, `src/services/transcriptionApi.js`, `src/utils/{captionUtils,languages,videoUtils}.js`, root package manifests.
- Validation: `backend/tests/test_accuracy.py`, new `backend/tests/test_thanglish.py`, `backend/scripts/benchmark_thanglish.py`, `backend/training/{lora.py,requirements.txt}`, `.gitignore` and this guide.
