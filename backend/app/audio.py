"""Audio preparation shared by every transcription engine.

Both engines always receive the *same* prepared audio, so A/B comparisons
are fair:

  original.wav   16 kHz mono PCM extracted from the video (media.extract_audio).
                 Always kept for the job: it is the timing reference.
  enhanced.wav   optional, conservative clean-up of the original (see
                 ENHANCE_FILTERS). The filters are sample-aligned (no delay),
                 so timestamps from enhanced audio still match the video.

`analyze_audio` reports level, clipping and silence so problems are surfaced
to the user instead of silently degrading accuracy. It never changes audio.
"""

import threading
import wave
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .errors import ProcessingError
from .media import run_ffmpeg

SAMPLE_RATE = 16000

# Deliberately gentle – aggressive denoising removes consonants and hurts ASR.
# Every filter here was measured to add zero delay (envelope cross-correlation
# against the original): afftdn (25 ms) and an uncompensated alimiter (5 ms)
# were rejected because they would shift caption timing.
#  highpass 70 Hz       removes rumble / handling noise below the voice range
#  afwtdn sigma=0.001   light wavelet noise reduction (delay-free)
#  dynaudnorm m=6       lifts quiet passages, max 6x gain, so loud parts are untouched
#  alimiter latency=1   prevents the gain stage from clipping, latency compensated
ENHANCE_FILTERS = "highpass=f=70,afwtdn=sigma=0.001,dynaudnorm=f=250:g=15:p=0.9:m=6,alimiter=limit=0.95:latency=1"


@dataclass
class AudioQuality:
    duration: float
    peak_dbfs: float | None
    rms_dbfs: float | None
    clipped_ratio: float  # share of samples at or near full scale
    silent_ratio: float  # share of 30 ms windows below -50 dBFS
    warnings: list[str]

    def to_dict(self) -> dict:
        return asdict(self)


def _db(value: float) -> float | None:
    return round(float(20 * np.log10(value)), 1) if value > 0 else None


def read_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as wav:
        if wav.getframerate() != SAMPLE_RATE or wav.getnchannels() != 1 or wav.getsampwidth() != 2:
            raise ProcessingError("audio_extraction_failed", "Extracted audio has an unexpected format.", 500)
        frames = wav.readframes(wav.getnframes())
    return np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0


def analyze_audio(path: Path) -> AudioQuality:
    audio = read_wav(path)
    duration = len(audio) / SAMPLE_RATE
    if len(audio) == 0:
        return AudioQuality(0.0, None, None, 0.0, 1.0, ["The audio track is empty."])
    peak = float(np.max(np.abs(audio)))
    rms = float(np.sqrt(np.mean(audio**2)))
    clipped = float(np.mean(np.abs(audio) >= 0.999))
    window = int(0.03 * SAMPLE_RATE)
    usable = len(audio) // window * window
    if usable:
        frames = audio[:usable].reshape(-1, window)
        frame_rms = np.sqrt(np.mean(frames**2, axis=1))
        silent = float(np.mean(frame_rms < 10 ** (-50 / 20)))
    else:
        silent = 1.0

    warnings = []
    if clipped > 0.001:
        warnings.append(f"About {clipped * 100:.1f}% of samples are clipped – distorted audio can cause recognition errors.")
    if rms > 0 and 20 * np.log10(rms) < -35:
        warnings.append("The speech is very quiet. Turning on audio enhancement may help.")
    if silent > 0.9:
        warnings.append("The recording is almost entirely silent.")
    return AudioQuality(round(duration, 3), _db(peak), _db(rms), round(clipped, 5), round(silent, 3), warnings)


def enhance_audio(source: Path, target: Path, cancel_event: threading.Event) -> None:
    """Writes a conservatively enhanced copy of `source` (same length and sample rate)."""
    code, stderr = run_ffmpeg(
        ["-loglevel", "error", "-y", "-i", str(source), "-af", ENHANCE_FILTERS,
         "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le", str(target)],
        cancel_event,
        "audio_enhancement_failed",
        "Enhancing the audio took too long.",
    )
    if code != 0 or not target.exists():
        raise ProcessingError("audio_enhancement_failed", "The audio could not be enhanced.", 500)


def encode_flac(source: Path, target: Path, cancel_event: threading.Event, start: float | None = None,
                duration: float | None = None) -> None:
    """Lossless FLAC copy (optionally a time slice) – identical samples, half the upload size."""
    args = ["-loglevel", "error", "-y"]
    if start is not None:
        args += ["-ss", f"{start:.3f}"]
    args += ["-i", str(source)]
    if duration is not None:
        args += ["-t", f"{duration:.3f}"]
    args += ["-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "flac", str(target)]
    code, _stderr = run_ffmpeg(args, cancel_event, "audio_encoding_failed", "Encoding the audio took too long.")
    if code != 0 or not target.exists():
        raise ProcessingError("audio_encoding_failed", "The audio could not be prepared for upload.", 500)
