# CaptionCraft AI developer handoff

This source snapshot includes the React/Vite editor, FastAPI backend, caption renderer, fonts, tests, synthetic evaluation clips and local AI setup code. It includes work that had not been committed yet. Start a new Git repository if you want version history from here.

## Windows setup

Use 64-bit Windows on an Intel or AMD PC. This project was run with [Python 3.12.10 x64](https://www.python.org/downloads/release/python-31210/) including the Python launcher and [Node.js 24 x64](https://nodejs.org/en/download) including npm. Install both, then reopen PowerShell. VS Code and Git are optional. A CPU works. Allow roughly 20 GB free for setup and models, plus room for your videos. The original machine has 16 GB RAM.

Extract the ZIP to a short writable path such as `C:\Projects`. In the extracted folder containing this README and package.json, open PowerShell. Run each step separately and wait for it to finish.

1. Install the web and backend dependencies with `.\setup-windows.cmd` in a fresh checkout. This uses npm ci, which replaces node_modules. The Python dependencies provide FFmpeg for the app.
2. Run `.\setup-windows.cmd models` for High Accuracy Thanglish. It downloads Whisper Large v3 (about 3.1 GB), the Qwen3 inspector (about 2.5 GB) and its CPU runtime. Other Whisper models download on first use if selected.
3. Run `.\setup-windows.cmd music` for optional Demucs background music separation. It installs PyTorch CPU and Demucs in a separate environment and downloads the vocal separation weights. If skipped, switch off background music removal.

Internet is required for installation and first downloads. No paid API key or separate text server is needed for local captions. Optional creative AI settings are described in `backend/.env.example`. Keep any private values in `backend/.env`.

## Start the project

Open two PowerShell windows in the folder containing package.json. Keep both running.

**Backend**

```powershell
cd backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Frontend**

```powershell
npm.cmd run dev
```

Open the URL printed by Vite, usually http://localhost:5173. Stop each process with Ctrl+C. Check http://127.0.0.1:8000/api/health and http://127.0.0.1:8000/api/transcription/options for model availability. Look for large-v3 in downloaded and true for inspector_available and music_available if installed.

## Continue development

Choose Thanglish, High Accuracy and Qwen3 final inspection. Try a short clip first. Three Whisper passes can take several minutes on CPU. Qwen3 checks text and can miss mistakes. Compare against the recording before publishing. Use Check audio for flagged lines. The next accuracy challenge is detecting English phrases misheard as Tamil syllables. See [THANGLISH.md](THANGLISH.md) for the pipeline.

* Start with `backend/app/transcription_service.py`, `thanglish.py`, `inspector.py` and `inspect_worker.py` for transcription. The UI starts at `src/pages/Editor.jsx`.
* Use disposable input copies and a separate temporary work directory when testing media processing directly. The app manages its own job directory.
* Personal clips, saved reviews, browser preferences, credentials, logs, local environments, downloaded models and Git history are excluded. Keep personal media outside the repository. Share any test clips privately with permission.

Run these checks from the project root after base setup.

```powershell
npm.cmd run build
node --test tests/captionReview.test.js
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests
```
