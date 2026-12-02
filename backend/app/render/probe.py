"""Video metadata for rendering.

Uses ffprobe when available (CAPTIONCRAFT_FFPROBE or on PATH). The
imageio-ffmpeg package bundles only ffmpeg, so otherwise the same facts are
read from ffmpeg's input banner. Width/height are *display* dimensions:
rotation metadata (phone videos) and non-square pixels are applied, the same
way browsers report videoWidth/videoHeight.
"""

import json
import os
import re
import shutil
import subprocess
import threading
from dataclasses import dataclass
from pathlib import Path

from ..errors import ProcessingError
from ..media import run_ffmpeg, unreadable_video_error


@dataclass
class VideoInfo:
    width: int  # display width (rotation and SAR applied)
    height: int
    coded_width: int
    coded_height: int
    sar: float
    rotation: int
    fps: float | None
    duration: float
    video_codec: str
    audio_codec: str | None
    audio_channels: int | None

    @property
    def has_audio(self) -> bool:
        return self.audio_codec is not None


_DURATION = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_VIDEO = re.compile(r"Stream #\d+:\d+[^:]*: Video: (\w+).*?, (\d+)x(\d+)(?: \[SAR (\d+):(\d+))?")
_FPS = re.compile(r"(\d+(?:\.\d+)?) fps")
_TBR = re.compile(r"(\d+(?:\.\d+)?k?) tbr")
_AUDIO = re.compile(r"Stream #\d+:\d+[^:]*: Audio: (\w+)[^\n]*?, (mono|stereo|[\d.]+(?:\(side\))?|\d+ channels)")
_ROTATION = re.compile(r"rotation of (-?\d+(?:\.\d+)?) degrees|rotate\s*:\s*(-?\d+)")
_CHANNELS = {"mono": 1, "stereo": 2}


def _ffprobe_exe() -> str | None:
    return os.getenv("CAPTIONCRAFT_FFPROBE") or shutil.which("ffprobe")


def _finish(codec, cw, ch, sar, rotation, fps, duration, audio_codec, channels) -> VideoInfo:
    rotation = int(round(rotation)) % 360
    width = int(round(cw * sar)) if sar and abs(sar - 1) > 1e-3 else cw
    height = ch
    if rotation in (90, 270):
        width, height = height, width
    if not duration or duration <= 0:
        raise ProcessingError("invalid_video", "Could not read the video's duration.", 422)
    return VideoInfo(width, height, cw, ch, sar or 1.0, rotation, fps, duration, codec, audio_codec, channels)


def _probe_with_ffprobe(exe: str, path: Path) -> VideoInfo:
    creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    out = subprocess.run(
        [exe, "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
        capture_output=True, timeout=60, creationflags=creationflags,
    )
    if out.returncode != 0:
        raise ProcessingError("invalid_video", "The video file could not be read.", 422)
    data = json.loads(out.stdout or b"{}")
    video = next((s for s in data.get("streams", []) if s.get("codec_type") == "video"), None)
    audio = next((s for s in data.get("streams", []) if s.get("codec_type") == "audio"), None)
    if not video:
        raise ProcessingError("no_video_stream", "This file has no video track.", 422)
    num, _, den = (video.get("sample_aspect_ratio") or "1:1").partition(":")
    sar = float(num) / float(den) if den and float(den) and float(num) else 1.0
    rotation = 0
    for side in video.get("side_data_list") or []:
        if "rotation" in side:
            rotation = -float(side["rotation"])
    rotation = rotation or float((video.get("tags") or {}).get("rotate", 0))
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    rn, _, rd = rate.partition("/")
    fps = float(rn) / float(rd) if rd and float(rd) else None
    duration = float(data.get("format", {}).get("duration") or video.get("duration") or 0)
    return _finish(video.get("codec_name", "unknown"), int(video["width"]), int(video["height"]), sar, rotation,
                   fps, duration, audio.get("codec_name") if audio else None, audio.get("channels") if audio else None)


def _probe_with_ffmpeg(path: Path, cancel_event: threading.Event) -> VideoInfo:
    _code, stderr = run_ffmpeg(["-i", str(path)], cancel_event, "render_failed", "Reading the video took too long.")
    unreadable = unreadable_video_error(stderr)
    if unreadable:
        raise unreadable
    video = _VIDEO.search(stderr)
    if not video:
        raise ProcessingError("no_video_stream", "This file has no video track.", 422)
    codec, cw, ch, sar_n, sar_d = video.groups()
    sar = float(sar_n) / float(sar_d) if sar_n and sar_d and float(sar_d) and float(sar_n) else 1.0
    stream_line = stderr[video.start(): stderr.find("\n", video.start())]
    fps_match = _FPS.search(stream_line)
    fps = float(fps_match.group(1)) if fps_match else None
    rotation_match = _ROTATION.search(stderr)
    # ffmpeg reports the display matrix rotation counter-clockwise (e.g. -90 for a portrait phone video).
    rotation = -float(rotation_match.group(1)) if rotation_match and rotation_match.group(1) else (
        float(rotation_match.group(2)) if rotation_match else 0.0
    )
    duration_match = _DURATION.search(stderr)
    duration = 0.0
    if duration_match:
        h, m, s = duration_match.groups()
        duration = int(h) * 3600 + int(m) * 60 + float(s)
    audio = _AUDIO.search(stderr)
    channels = None
    if audio:
        layout = audio.group(2)
        channels = _CHANNELS.get(layout) or (int(float(re.match(r"[\d.]+", layout).group())) if re.match(r"[\d.]+", layout) else None)
        if channels and "." in layout:  # e.g. 5.1
            channels = int(round(sum(float(x) for x in layout.split("(")[0].split("."))))
    return _finish(codec, int(cw), int(ch), sar, rotation, fps, duration, audio.group(1) if audio else None, channels)


def probe_video(path: Path, cancel_event: threading.Event) -> VideoInfo:
    exe = _ffprobe_exe()
    if exe:
        return _probe_with_ffprobe(exe, path)
    return _probe_with_ffmpeg(path, cancel_event)
