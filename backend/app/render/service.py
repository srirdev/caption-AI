"""Video export: burns styled captions and text overlays into an MP4.

Stages (reported to the client):
  preparing_project   validate settings and spec, probe the source video
  processing_captions build caption events (animation sampled per frame)
  rendering_overlays  build text-overlay events, write the ASS script
  encoding_video      FFmpeg: resize/crop/pad, fps, libass, H.264 (+ real % progress)
  finalizing          verify the output (streams, size, duration)

Output: MP4 (H.264 High, yuv420p, +faststart). Audio is stream-copied when
it is already AAC/MP3, otherwise encoded to AAC.
"""

import logging
import math
import threading
from collections.abc import Callable
from pathlib import Path

from .. import config
from ..errors import ProcessingError
from ..media import run_ffmpeg, unreadable_video_error
from .ass_builder import build_ass
from .fonts import ass_fontsdir_arg, fonts_available
from .probe import VideoInfo, probe_video
from .spec import scale_spec, validate_spec

logger = logging.getLogger("captioncraft.render")

RESOLUTIONS = {"480p": 480, "720p": 720, "1080p": 1080, "original": None}
ASPECTS = {"original": None, "9:16": 9 / 16, "16:9": 16 / 9, "1:1": 1.0}
FRAME_RATES = {"original": None, "24": 24, "30": 30, "60": 60}
QUALITY = {  # x264 preset / CRF / AAC bitrate when re-encoding audio
    "standard": ("veryfast", 23, "160k"),
    "high": ("fast", 20, "192k"),
    "maximum": ("medium", 17, "256k"),
}
FIT_MODES = {"crop", "fit"}
COPYABLE_AUDIO = {"aac", "mp3"}
MIN_SOURCE_FPS_FOR_60 = 50


def validate_settings(raw: dict) -> dict:
    if not isinstance(raw, dict):
        raise ProcessingError("invalid_settings", "Export settings are missing.")
    settings = {
        "resolution": raw.get("resolution", "original"),
        "aspect": raw.get("aspect", "original"),
        "fps": str(raw.get("fps", "original")),
        "quality": raw.get("quality", "high"),
        "fit": raw.get("fit", "crop"),
    }
    for key, allowed in (("resolution", RESOLUTIONS), ("aspect", ASPECTS), ("fps", FRAME_RATES),
                         ("quality", QUALITY), ("fit", FIT_MODES)):
        if settings[key] not in allowed:
            raise ProcessingError("invalid_settings", f"Unsupported {key} '{settings[key]}'.")
    return settings


def even(value: float) -> int:
    # floor(x + 0.5) rounds halves up like JavaScript's Math.round (Python's round() is banker's).
    return max(2, math.floor(value / 2 + 0.5) * 2)


def output_size(width: int, height: int, resolution: str, aspect: str) -> tuple[int, int]:
    """Same formula as outputSize() in src/utils/exportOptions.js."""
    short = RESOLUTIONS[resolution]
    ratio = ASPECTS[aspect] or width / height
    if short is None:
        if ASPECTS[aspect] is None:
            return even(width), even(height)
        short = min(width, height)
    if ratio >= 1:
        return even(short * ratio), even(short)
    return even(short), even(short / ratio)


def geometry_filters(info: VideoInfo, out_w: int, out_h: int, aspect: str, fit: str) -> list[str]:
    filters = []
    if abs(info.sar - 1) > 1e-3:
        filters.append("scale=trunc(iw*sar/2)*2:ih,setsar=1")
    same_shape = abs(info.width / info.height - out_w / out_h) < 0.01
    if aspect == "original" or same_shape:
        if (info.width, info.height) != (out_w, out_h):
            filters.append(f"scale={out_w}:{out_h}:flags=lanczos")
    elif fit == "crop":
        filters.append(f"scale={out_w}:{out_h}:force_original_aspect_ratio=increase:flags=lanczos,crop={out_w}:{out_h}")
    else:
        filters.append(
            f"scale={out_w}:{out_h}:force_original_aspect_ratio=decrease:flags=lanczos,"
            f"pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:color=black"
        )
    filters.append("setsar=1")
    return filters


def render_video(
    work_dir: Path,
    video_path: Path,
    raw_spec: dict,
    raw_settings: dict,
    file_stem: str,
    cancel_event: threading.Event,
    report: Callable[[str, float, str | None], None],
) -> dict:
    # 1. Preparing ------------------------------------------------------------
    report("preparing_project", 0.0, "Checking the video and project")
    if not fonts_available():
        raise ProcessingError(
            "fonts_missing", "Caption fonts are not installed on the server. Run backend/scripts/download_fonts.py.", 500
        )
    settings = validate_settings(raw_settings)
    spec = validate_spec(raw_spec)
    info = probe_video(video_path, cancel_event)
    if info.duration > config.MAX_RENDER_SECONDS:
        raise ProcessingError(
            "video_too_long", f"Videos longer than {config.MAX_RENDER_SECONDS // 60} minutes can't be exported.", 413
        )
    out_w, out_h = output_size(info.width, info.height, settings["resolution"], settings["aspect"])
    if settings["fps"] == "60" and (info.fps or 0) < MIN_SOURCE_FPS_FOR_60:
        raise ProcessingError("invalid_settings", "60 FPS needs a source video of at least 50 FPS.")
    fps = float(FRAME_RATES[settings["fps"]] or info.fps or 30)
    grid_fps = min(120.0, max(10.0, fps))  # timing grid for animation sampling

    # The editor measured the layout in a frame of the same shape; rescale if its size differs.
    measured_w, measured_h = spec["output"]["width"], spec["output"]["height"]
    if abs(measured_w / measured_h - out_w / out_h) > 0.01:
        raise ProcessingError(
            "spec_mismatch", "The project layout doesn't match the export frame. Please try exporting again.", 422
        )
    spec = scale_spec(spec, out_w / measured_w)

    # 2-3. Captions, then overlays -----------------------------------------------
    captions = [i for i in spec["items"] if i["kind"] == "caption"]
    report("processing_captions", 0.0, f"Preparing {len(captions)} caption(s)")

    def on_item(index: int, total: int, kind: str) -> None:
        if kind == "overlay":
            report("rendering_overlays", index / max(total, 1), "Preparing text overlays")
        else:
            report("processing_captions", index / max(total, 1), None)

    ass_text, event_count = build_ass(spec, out_w, out_h, grid_fps, info.duration, on_item)
    report("rendering_overlays", 1.0, "Writing text layers")
    (work_dir / "layers.ass").write_text(ass_text, encoding="utf-8")

    # 4. Encode --------------------------------------------------------------------
    preset, crf, audio_bitrate = QUALITY[settings["quality"]]
    filters = geometry_filters(info, out_w, out_h, settings["aspect"], settings["fit"])
    if FRAME_RATES[settings["fps"]]:
        filters.append(f"fps={FRAME_RATES[settings['fps']]}")
    if spec["items"]:
        filters.append(f"ass=filename=layers.ass:fontsdir={ass_fontsdir_arg()}")
    filters.append("format=yuv420p")

    partial = work_dir / "export.partial.mp4"
    final = work_dir / "export.mp4"
    audio_args: list[str]
    if not info.has_audio:
        audio_args, audio_note = ["-an"], "No audio track"
    elif info.audio_codec in COPYABLE_AUDIO:
        audio_args, audio_note = ["-c:a", "copy"], f"Original {info.audio_codec.upper()} audio (copied without re-encoding)"
    else:
        audio_args, audio_note = ["-c:a", "aac", "-b:a", audio_bitrate], f"Re-encoded from {info.audio_codec} to AAC {audio_bitrate}"

    args = [
        "-loglevel", "error", "-y",
        "-i", str(video_path),
        "-map", "0:v:0", "-map", "0:a:0?",
        "-vf", ",".join(filters),
        "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-profile:v", "high", "-pix_fmt", "yuv420p",
        *(["-threads", str(config.RENDER_THREADS)] if config.RENDER_THREADS else []),
        *audio_args,
        "-movflags", "+faststart",
        "-map_metadata", "-1",
        "-progress", "pipe:1", "-nostats",
        partial.name,
    ]

    def on_progress(line: str) -> None:
        key, _, value = line.partition("=")
        if key in ("out_time_us", "out_time_ms") and value.strip().isdigit():
            seconds = int(value) / 1_000_000
            report("encoding_video", min(0.999, seconds / info.duration), None)

    report("encoding_video", 0.0, f"Encoding {out_w}×{out_h} H.264")
    logger.info("Render: %dx%d @ %s fps, %d text events, quality=%s", out_w, out_h, settings["fps"], event_count, settings["quality"])
    try:
        code, stderr = run_ffmpeg(args, cancel_event, "render_timeout", "Rendering took too long.",
                                  on_stdout_line=on_progress, cwd=work_dir)
        if code != 0:
            unreadable = unreadable_video_error(stderr)
            if unreadable:
                raise unreadable
            logger.warning("FFmpeg render failed: %s", stderr.strip().splitlines()[-1:] or "no output")
            raise ProcessingError("render_failed", "FFmpeg could not render this video. Please try different settings.", 500)
    except BaseException:
        partial.unlink(missing_ok=True)  # Never leave an incomplete MP4 behind.
        raise
    finally:
        video_path.unlink(missing_ok=True)  # The source upload is no longer needed.
        (work_dir / "layers.ass").unlink(missing_ok=True)

    # 5. Verify -----------------------------------------------------------------------
    report("finalizing", 1.0, "Verifying the MP4")
    try:
        result = probe_video(partial, cancel_event)
    except ProcessingError:
        partial.unlink(missing_ok=True)
        raise ProcessingError("render_failed", "The rendered file could not be verified.", 500)
    size = partial.stat().st_size if partial.exists() else 0
    problems = []
    if size == 0:
        problems.append("empty file")
    if (result.width, result.height) != (out_w, out_h):
        problems.append(f"size {result.width}x{result.height}")
    if abs(result.duration - info.duration) > max(0.5, info.duration * 0.02):
        problems.append(f"duration {result.duration:.2f}s vs {info.duration:.2f}s")
    if info.has_audio and not result.has_audio:
        problems.append("missing audio")
    if problems:
        partial.unlink(missing_ok=True)
        logger.warning("Render verification failed: %s", ", ".join(problems))
        raise ProcessingError("render_failed", "The rendered video failed verification. Please try again.", 500)
    partial.replace(final)

    return {
        "file_name": f"{file_stem}-captioncraft.mp4",
        "size_bytes": size,
        "width": out_w,
        "height": out_h,
        "fps": round(result.fps or fps, 3),
        "duration": round(result.duration, 3),
        "video_codec": "H.264 (High profile)",
        "audio": audio_note,
        "quality": settings["quality"],
        "settings": settings,
        "text_events": event_count,
    }
