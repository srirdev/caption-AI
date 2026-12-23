@echo off
setlocal
cd /d "%~dp0"
if /i "%~1"=="models" goto models
if /i "%~1"=="music" goto music
if not "%~1"=="" exit /b 2
node --version || goto failed
py -3.12 --version || goto failed
if not exist "backend\.venv\Scripts\python.exe" (
  py -3.12 -m venv backend\.venv || goto failed
)
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt || goto failed
call npm.cmd ci || goto failed
echo Base setup complete. See README.md for models and startup.
exit /b 0

:models
set "HF_HUB_DISABLE_XET=1"
set "HF_HUB_DOWNLOAD_TIMEOUT=120"
backend\.venv\Scripts\python.exe -c "from faster_whisper.utils import download_model; download_model('large-v3',cache_dir='backend/models')" || goto failed
backend\.venv\Scripts\python.exe backend\scripts\install_inspector.py || goto failed
echo Large v3 and Qwen3 installed.
exit /b 0

:music
set "TORCH_HOME=%CD%\backend\models\torch"
set "MUSIC_PY=backend\models\demucs-env\Scripts\python.exe"
if not exist "%MUSIC_PY%" (
  py -3.12 -m venv backend\models\demucs-env || goto failed
)
"%MUSIC_PY%" -m pip install torch==2.6.0 torchaudio==2.6.0 --index-url https://download.pytorch.org/whl/cpu || goto failed
"%MUSIC_PY%" -m pip install demucs==4.0.1 soundfile==0.14.0 || goto failed
"%MUSIC_PY%" -c "from demucs.pretrained import get_model; get_model('htdemucs')" || goto failed
echo Music separation installed. Restart the backend to detect it.
exit /b 0

:failed
echo Setup stopped. Check the first error above and retry the same step.
exit /b 1
