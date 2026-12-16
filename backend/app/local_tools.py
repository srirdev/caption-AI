import json
import logging
import subprocess
import time
from pathlib import Path

from . import config
from .errors import ProcessingCancelled, ProcessingError
from .media import extract_audio

logger = logging.getLogger(__name__)


def run_local(command, cancel, timeout):
    with subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL) as process:
        deadline = time.monotonic() + timeout
        try:
            while process.poll() is None:
                if cancel.wait(0.2):
                    raise ProcessingCancelled()
                if time.monotonic() > deadline:
                    raise TimeoutError(command[0])
            if process.returncode:
                raise subprocess.CalledProcessError(process.returncode, command)
        finally:
            if process.poll() is None:
                process.kill()


def separate(source, cancel):
    from .transcriber import transcriber
    transcriber.unload()
    try:
        run_local([config.DEMUCS_PYTHON, "-m", "demucs", "-n", "htdemucs", "--two-stems", "vocals",
                   "-o", str(source.parent), str(source)], cancel, config.FFMPEG_TIMEOUT_SECONDS)
        vocals = source.parent / "htdemucs" / source.stem / "vocals.wav"
        target = source.parent / "speech.wav"
        extract_audio(vocals, target, cancel)
        return target
    except (OSError, subprocess.SubprocessError, ProcessingError) as exc:
        logger.exception("Music separation failed")
        raise ProcessingError("music_failed", "Check the Demucs environment and htdemucs weights or disable music removal.") from exc


def indic_words(words, directory, cancel, language="ta"):
    source = directory / "indic-input.json"
    target = directory / "indic-output.json"
    source.write_text(json.dumps(sorted(set(words))), encoding="utf-8")
    run_local([config.INDICXLIT_PYTHON, str(Path(__file__).with_name("xlit_worker.py")), language,
               str(source), str(target)], cancel, 300)
    return json.loads(target.read_text(encoding="utf-8"))
