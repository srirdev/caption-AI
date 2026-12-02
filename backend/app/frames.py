"""Scene detection and representative frame extraction with FFmpeg.

Only a handful of frames are extracted (at most config.ANALYSIS_MAX_FRAMES),
never every frame. Scene boundaries come from FFmpeg's scene-change score, so
scene timings are measured from the video itself rather than guessed.
"""

import base64
import re
import threading
from dataclasses import dataclass
from pathlib import Path

from . import config
from .errors import ProcessingError
from .media import run_ffmpeg, unreadable_video_error

MIN_SCENE_SECONDS = 1.0
THUMBNAIL_WIDTH = 192

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_PTS_TIME_RE = re.compile(r"pts_time:\s*([0-9.]+)")


@dataclass
class Scene:
    id: str
    start: float
    end: float

    @property
    def length(self) -> float:
        return self.end - self.start


@dataclass
class Frame:
    scene_id: str
    time: float
    path: Path
    thumbnail: str  # data: URL for the UI (small JPEG)


def probe_duration(video_path: Path, cancel_event: threading.Event) -> float | None:
    """Reads the container duration from ffmpeg's input banner."""
    _code, stderr = run_ffmpeg(
        ["-i", str(video_path)], cancel_event, "analysis_failed", "Reading the video took too long."
    )
    unreadable = unreadable_video_error(stderr)
    if unreadable:
        raise unreadable
    match = _DURATION_RE.search(stderr)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def detect_scene_changes(video_path: Path, cancel_event: threading.Event) -> list[float]:
    """Timestamps where the picture changes substantially (FFmpeg scene score)."""
    threshold = config.ANALYSIS_SCENE_THRESHOLD
    # Downscaled, 10 fps is plenty for cut detection and keeps long videos fast.
    video_filter = f"fps=10,scale=256:-2,select='gt(scene\\,{threshold})',showinfo"
    code, stderr = run_ffmpeg(
        ["-loglevel", "info", "-i", str(video_path), "-an", "-sn", "-vf", video_filter, "-f", "null", "-"],
        cancel_event,
        "analysis_failed",
        "Detecting scenes took too long.",
    )
    if code != 0:
        unreadable = unreadable_video_error(stderr)
        if unreadable:
            raise unreadable
        if "matches no streams" in stderr or "does not contain any stream" in stderr:
            raise ProcessingError("no_video_stream", "This file has no video track to analyze.", 422)
        raise ProcessingError("analysis_failed", "FFmpeg could not read this video's frames.", 500)
    return sorted({round(float(t), 3) for line in stderr.splitlines() if "showinfo" in line
                   for t in _PTS_TIME_RE.findall(line)})


def build_scenes(boundaries: list[float], duration: float) -> list[Scene]:
    """Turns cut timestamps into scenes, dropping very short ones and capping the count."""
    cuts = [0.0]
    for t in boundaries:
        if t - cuts[-1] >= MIN_SCENE_SECONDS and duration - t >= MIN_SCENE_SECONDS:
            cuts.append(t)
    spans = [[start, end] for start, end in zip(cuts, cuts[1:] + [duration])]

    # Too many scenes: merge the shortest one into its shorter neighbour.
    while len(spans) > config.ANALYSIS_MAX_SCENES:
        i = min(range(len(spans)), key=lambda k: spans[k][1] - spans[k][0])
        if i == 0:
            j = 1
        elif i == len(spans) - 1:
            j = i - 1
        else:
            left, right = spans[i - 1], spans[i + 1]
            j = i - 1 if left[1] - left[0] <= right[1] - right[0] else i + 1
        a, b = sorted((i, j))
        spans[a:b + 1] = [[spans[a][0], spans[b][1]]]

    return [Scene(id=f"scene_{n}", start=round(s, 3), end=round(e, 3)) for n, (s, e) in enumerate(spans, 1)]


def plan_frame_times(scenes: list[Scene]) -> list[tuple[str, float]]:
    """Picks representative timestamps: one per scene, extra samples in long scenes."""
    budget = max(1, config.ANALYSIS_MAX_FRAMES)
    if len(scenes) >= budget:
        # Keep the longest scenes, in time order.
        chosen = sorted(sorted(scenes, key=lambda s: s.length, reverse=True)[:budget], key=lambda s: s.start)
        return [(s.id, round(s.start + s.length / 2, 3)) for s in chosen]

    total = sum(s.length for s in scenes) or 1.0
    counts = {s.id: 1 for s in scenes}
    spare = budget - len(scenes)
    # Give spare samples to scenes in proportion to their length.
    for s in sorted(scenes, key=lambda s: s.length, reverse=True):
        extra = min(spare, int(round((s.length / total) * (budget - len(scenes)))))
        counts[s.id] += extra
        spare -= extra
    times = []
    for s in scenes:
        n = counts[s.id]
        times += [(s.id, round(s.start + s.length * (k + 0.5) / n, 3)) for k in range(n)]
    return times


def extract_frames(
    video_path: Path, plan: list[tuple[str, float]], out_dir: Path, cancel_event: threading.Event
) -> list[Frame]:
    """Extracts one analysis-size JPEG and one thumbnail per planned timestamp."""
    frames: list[Frame] = []
    width = config.ANALYSIS_FRAME_WIDTH
    for index, (scene_id, t) in enumerate(plan):
        frame_path = out_dir / f"frame_{index:02d}.jpg"
        thumb_path = out_dir / f"thumb_{index:02d}.jpg"
        code, stderr = run_ffmpeg(
            [
                "-loglevel", "error", "-y",
                "-ss", f"{t:.3f}", "-i", str(video_path),
                "-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "3", str(frame_path),
                "-frames:v", "1", "-vf", f"scale={THUMBNAIL_WIDTH}:-2", "-q:v", "6", str(thumb_path),
            ],
            cancel_event,
            "analysis_failed",
            "Extracting frames took too long.",
        )
        if code != 0 or not frame_path.exists():
            unreadable = unreadable_video_error(stderr)
            if unreadable:
                raise unreadable
            continue  # A single undecodable frame shouldn't fail the whole analysis.
        thumbnail = "data:image/jpeg;base64," + base64.b64encode(thumb_path.read_bytes()).decode("ascii")
        thumb_path.unlink(missing_ok=True)
        frames.append(Frame(scene_id=scene_id, time=t, path=frame_path, thumbnail=thumbnail))
    if not frames:
        raise ProcessingError("analysis_failed", "No frames could be extracted from this video.", 422)
    return frames
