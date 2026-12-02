"""Video analysis: FFmpeg scenes + frames, AI frame descriptions, transcript-aware summary.

Pipeline
  1. Probe duration and detect scene changes with FFmpeg (no AI involved).
  2. Extract a few representative frames (config.ANALYSIS_MAX_FRAMES).
     The uploaded video is deleted right after this step.
  3. If an AI model is configured: describe each frame, then summarise the
     video using the frame descriptions plus the existing transcript.
     Frames are deleted as soon as they have been described.

Grounding rules enforced here (not just requested in prompts):
  * Scene times always come from FFmpeg, never from the model.
  * "Moments" must reference an existing scene or transcript line; their
    times are copied from that anchor.
  * A location name is kept only if it appears in text the model read from a
    frame, a visible landmark clue, or the transcript.
"""

import json
import logging
import threading
from pathlib import Path
from typing import Callable

from . import ai_client
from .errors import ProcessingCancelled, ProcessingError
from .frames import build_scenes, detect_scene_changes, extract_frames, plan_frame_times, probe_duration

logger = logging.getLogger("captioncraft.analysis")

MAX_TRANSCRIPT_LINES = 120
MAX_TRANSCRIPT_CHARS = 6000

FRAME_SYSTEM_PROMPT = (
    "You describe single video frames factually for a video editing tool. Describe only what is "
    "clearly visible. Do not identify people by name, do not guess brands, and do not guess "
    "locations: give a place name only if it is written in the frame or the landmark is "
    "unmistakable. If something is unclear, say so. Reply with a JSON object only."
)

FRAME_INSTRUCTIONS = (
    'Return JSON: {"description": "1-2 factual sentences", "subjects": ["main visible subjects"], '
    '"activities": ["what is happening, if anything"], "setting": "short phrase, e.g. indoor kitchen", '
    '"visible_text": "readable text in the frame, or empty", '
    '"location_clue": "place name only if written in the frame or an unmistakable landmark, else empty"}'
)

SUMMARY_SYSTEM_PROMPT = (
    "You summarise videos for an editing tool using ONLY the provided frame descriptions and "
    "transcript. Never invent places, people, events or activities that are not supported by them. "
    "Every anchor you return must be one of the ids provided. Reply with a JSON object only."
)

SUMMARY_INSTRUCTIONS = (
    "Return JSON: {"
    '"summary": "2-3 sentences describing the whole video", '
    '"content_type": "e.g. travel vlog, tutorial, product video, event, unknown", '
    '"mood": "overall mood in a few words", '
    '"main_subjects": ["..."], "activities": ["..."], '
    '"location": {"name": "place name or null", "evidence": "where the name came from, or null"}, '
    '"scenes": [{"id": "scene id from the list", "title": "3-6 words", "description": "one sentence"}], '
    '"moments": [{"anchor": "a scene id or caption id from the lists", "label": "short label", '
    '"reason": "why it stands out"}]'
    "}. Include every scene id once. Give 2-5 moments. Use location.name only if the place name "
    "appears in visible_text, location_clue or the transcript; otherwise null."
)


def normalize_transcript(raw) -> list[dict]:
    """Validates client-provided caption lines: [{id, start, end, text}]."""
    lines: list[dict] = []
    total = 0
    if not isinstance(raw, list):
        return lines
    for item in raw[:MAX_TRANSCRIPT_LINES]:
        if not isinstance(item, dict):
            continue
        try:
            start, end = float(item.get("start")), float(item.get("end"))
        except (TypeError, ValueError):
            continue
        text = " ".join(str(item.get("text", "")).split())[:300]
        if not text or end <= start or start < 0:
            continue
        total += len(text)
        if total > MAX_TRANSCRIPT_CHARS:
            break
        lines.append({"id": str(item.get("id") or f"caption_{len(lines) + 1:03d}")[:40], "start": round(start, 3),
                      "end": round(end, 3), "text": text})
    return lines


def _clean_list(value, limit: int = 8) -> list[str]:
    if not isinstance(value, list):
        return []
    return [" ".join(str(v).split())[:80] for v in value if str(v).strip()][:limit]


def _clean_str(value, limit: int = 400) -> str:
    return " ".join(str(value or "").split())[:limit]


def _grounded_location(location, evidence_texts: list[str]) -> dict | None:
    if not isinstance(location, dict):
        return None
    name = _clean_str(location.get("name"), 80)
    if not name or name.lower() in {"null", "none", "unknown", "n/a"}:
        return None
    haystack = " ".join(evidence_texts).lower()
    if name.lower() not in haystack:
        logger.info("Dropped ungrounded location suggested by the model")
        return None
    return {"name": name, "evidence": _clean_str(location.get("evidence"), 120) or "frame text or transcript"}


def analyze_video(
    work_dir: Path,
    video_path: Path,
    duration_hint: float | None,
    transcript: list[dict],
    cancel_event: threading.Event,
    report: Callable[[str, float, str | None], None],
) -> dict:
    def check_cancel() -> None:
        if cancel_event.is_set():
            raise ProcessingCancelled()

    # 1. Scenes ----------------------------------------------------------------
    report("detecting_scenes", 0.0, "Finding scene changes")
    duration = probe_duration(video_path, cancel_event) or duration_hint
    if not duration or duration <= 0:
        raise ProcessingError("analysis_failed", "Could not determine the video's duration.", 422)
    boundaries = detect_scene_changes(video_path, cancel_event)
    scenes = build_scenes(boundaries, duration)
    check_cancel()

    # 2. Frames ----------------------------------------------------------------
    report("extracting_frames", 0.0, f"Extracting key frames from {len(scenes)} scene(s)")
    frames = extract_frames(video_path, plan_frame_times(scenes), work_dir, cancel_event)
    video_path.unlink(missing_ok=True)  # Only the extracted frames are needed from here on.
    check_cancel()

    scene_payload = [
        {"id": s.id, "start": s.start, "end": s.end, "thumbnail": next((f.thumbnail for f in frames if f.scene_id == s.id), None),
         "title": None, "description": None, "frames": []}
        for s in scenes
    ]
    by_id = {s["id"]: s for s in scene_payload}
    result = {
        "duration": round(duration, 3),
        "scene_detection": "ffmpeg",
        "scenes": scene_payload,
        "frames_extracted": len(frames),
        "frames_analyzed": 0,
        "transcript_lines_used": len(transcript),
        "ai_used": False,
        "ai_message": None,
        "model": None,
        "summary": None,
        "content_type": None,
        "mood": None,
        "main_subjects": [],
        "activities": [],
        "location": None,
        "moments": [],
    }

    if not ai_client.is_configured():
        for f in frames:
            f.path.unlink(missing_ok=True)
        result["ai_message"] = ai_client.NOT_CONFIGURED_MESSAGE
        return result

    client = ai_client.get_client()
    result["model"] = {"vision": client.vision_model, "text": client.text_model}

    # 3a. Describe frames ---------------------------------------------------------
    evidence: list[str] = [line["text"] for line in transcript]
    for index, frame in enumerate(frames):
        check_cancel()
        report("analyzing_frames", index / len(frames), f"Describing frame {index + 1} of {len(frames)}")
        try:
            data = client.chat(
                [
                    {"role": "system", "content": FRAME_SYSTEM_PROMPT},
                    {"role": "user", "content": [
                        {"type": "text", "text": f"Frame at {frame.time:.1f}s of a {duration:.0f}s video. {FRAME_INSTRUCTIONS}"},
                        ai_client.image_part(frame.path),
                    ]},
                ],
                vision=True,
                max_tokens=350,
                temperature=0.2,
            )
        finally:
            frame.path.unlink(missing_ok=True)  # Each frame is deleted as soon as it has been sent.
        description = {
            "time": frame.time,
            "description": _clean_str(data.get("description")),
            "subjects": _clean_list(data.get("subjects")),
            "activities": _clean_list(data.get("activities")),
            "setting": _clean_str(data.get("setting"), 100),
            "visible_text": _clean_str(data.get("visible_text"), 200),
            "location_clue": _clean_str(data.get("location_clue"), 100),
        }
        evidence += [description["visible_text"], description["location_clue"]]
        by_id[frame.scene_id]["frames"].append(description)
        result["frames_analyzed"] += 1

    # 3b. Summarise with transcript context ----------------------------------------
    check_cancel()
    report("summarizing", 1.0, "Combining scenes and transcript")
    scene_lines = [
        {"id": s["id"], "start": s["start"], "end": s["end"],
         "frames": [{k: v for k, v in f.items() if v} for f in s["frames"]]}
        for s in scene_payload
    ]
    prompt = {
        "video_duration_seconds": round(duration, 1),
        "scenes": scene_lines,
        "transcript": [{"id": t["id"], "start": t["start"], "end": t["end"], "text": t["text"]} for t in transcript]
        or "No speech transcript is available.",
    }
    data = client.chat(
        [
            {"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
            {"role": "user", "content": f"{json.dumps(prompt, ensure_ascii=False)}\n\n{SUMMARY_INSTRUCTIONS}"},
        ],
        max_tokens=1200,
        temperature=0.2,
    )

    for item in data.get("scenes") or []:
        if isinstance(item, dict) and item.get("id") in by_id:
            by_id[item["id"]]["title"] = _clean_str(item.get("title"), 60) or None
            by_id[item["id"]]["description"] = _clean_str(item.get("description"), 240) or None
    for scene in scene_payload:  # Fall back to the scene's own frame description.
        if not scene["description"] and scene["frames"]:
            scene["description"] = scene["frames"][0]["description"] or None

    captions_by_id = {t["id"]: t for t in transcript}
    moments = []
    for item in data.get("moments") or []:
        if not isinstance(item, dict):
            continue
        anchor = str(item.get("anchor") or "")
        source = by_id.get(anchor) or captions_by_id.get(anchor)
        if not source:
            continue  # Ungrounded moment – no real timestamp to attach it to.
        moments.append({
            "id": f"moment_{len(moments) + 1}",
            "anchor": anchor,
            "anchor_type": "scene" if anchor in by_id else "transcript",
            "start": source["start"],
            "end": source["end"],
            "label": _clean_str(item.get("label"), 80),
            "reason": _clean_str(item.get("reason"), 200),
        })

    result.update({
        "ai_used": True,
        "summary": _clean_str(data.get("summary"), 600) or None,
        "content_type": _clean_str(data.get("content_type"), 60) or None,
        "mood": _clean_str(data.get("mood"), 60) or None,
        "main_subjects": _clean_list(data.get("main_subjects")),
        "activities": _clean_list(data.get("activities")),
        "location": _grounded_location(data.get("location"), evidence),
        "moments": moments[:6],
    })
    return result
