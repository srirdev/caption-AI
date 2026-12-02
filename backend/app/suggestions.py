"""Turns raw model output into validated, timed creative-text suggestions.

The model never chooses timestamps. It picks an *anchor* – the video start or
end, a detected scene id, or a transcript line id – and the timing is copied
from that anchor here, so every suggested time comes from FFmpeg scene
detection or the speech transcript.
"""

import re
import uuid

# Settings vocabulary (mirrors src/data/creativeOptions.js).
TEXT_TYPES = {
    "opening_hook": "Opening Hook",
    "main_title": "Main Title",
    "scene_highlight": "Scene Highlight",
    "storytelling": "Storytelling",
    "emotional": "Emotional Text",
    "closing": "Closing Text",
    "call_to_action": "Call to Action",
}
WRITING_STYLES = {
    "cinematic": "Cinematic",
    "viral": "Viral Social Media",
    "minimal": "Minimal",
    "professional": "Professional",
    "casual_vlog": "Casual Vlog",
    "travel": "Travel",
    "inspirational": "Inspirational",
    "funny": "Funny",
}
TONES = {
    "exciting": "Exciting",
    "emotional": "Emotional",
    "informative": "Informative",
    "dramatic": "Dramatic",
    "friendly": "Friendly",
    "humorous": "Humorous",
}

# Phase 3 caption template recommended for each writing style.
STYLE_TEMPLATES = {
    "cinematic": "cinematic",
    "viral": "viralOrange",
    "minimal": "minimal",
    "professional": "classic",
    "casual_vlog": "yellowHighlight",
    "travel": "travelVlog",
    "inspirational": "cinematic",
    "funny": "boldCreator",
}

# Which anchors each text type may use.
FIXED_ANCHOR = {"opening_hook": "video_start", "main_title": "video_start", "closing": "video_end", "call_to_action": "video_end"}
SCENE_ONLY = {"scene_highlight"}

SCRIPT_PATTERNS = {
    "en": re.compile(r"[A-Za-z]"),
    "ta": re.compile(r"[஀-௿]"),
    "hi": re.compile(r"[ऀ-ॿ]"),
    "ml": re.compile(r"[ഀ-ൿ]"),
    "te": re.compile(r"[ఀ-౿]"),
    "kn": re.compile(r"[ಀ-೿]"),
}

OPENING_SECONDS = 3.5
CLOSING_SECONDS = 3.5
MAX_OVERLAY_SECONDS = 5.0
MIN_OVERLAY_SECONDS = 1.5
MAX_TEXT_CHARS = 120


def clean_text(value) -> str:
    text = " ".join(str(value or "").split())
    return text.strip("\"'“”‘’`").strip()[:MAX_TEXT_CHARS]


def normalize_key(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text.lower()).strip()


def matches_language(text: str, language: str) -> bool:
    pattern = SCRIPT_PATTERNS.get(language)
    return bool(pattern and pattern.search(text))


def allowed_anchors(text_type: str, scenes: list[dict], transcript: list[dict]) -> list[str]:
    if text_type in FIXED_ANCHOR:
        return [FIXED_ANCHOR[text_type]]
    anchors = [s["id"] for s in scenes]
    if text_type not in SCENE_ONLY:
        anchors += [t["id"] for t in transcript]
    return anchors


def resolve_timing(anchor: str, duration: float, scenes: dict, transcript: dict) -> tuple[str, str, float, float]:
    """Returns (anchor, anchor_label, start, end) for a validated anchor, always within the video."""
    if anchor == "video_start":
        first_scene_end = min((s["end"] for s in scenes.values()), default=duration)
        end = first_scene_end if first_scene_end >= MIN_OVERLAY_SECONDS else OPENING_SECONDS
        return anchor, "Video start", 0.0, round(min(end, OPENING_SECONDS, duration), 2)
    if anchor == "video_end":
        return anchor, "Video end", round(max(0.0, duration - CLOSING_SECONDS), 2), round(duration, 2)

    source = scenes.get(anchor) or transcript[anchor]
    label = (
        f"Scene {anchor.split('_')[-1]}" + (f" · {source['title']}" if source.get("title") else "")
        if anchor in scenes
        else "Speech · “" + source["text"][:40] + ("…”" if len(source["text"]) > 40 else "”")
    )
    start = source["start"]
    end = min(source["end"], start + MAX_OVERLAY_SECONDS)
    if end - start < MIN_OVERLAY_SECONDS:  # Too short to read – extend, staying inside the video.
        end = min(duration, start + MIN_OVERLAY_SECONDS)
    return anchor, label, round(start, 2), round(end, 2)


def format_suggestions(raw: dict, *, settings: dict, analysis: dict, transcript: list[dict], avoid: list[str]) -> tuple[list[dict], int]:
    """Validates model output. Returns (suggestions, number rejected for wrong language)."""
    duration = float(analysis["duration"])
    scenes = {s["id"]: s for s in analysis.get("scenes", [])}
    lines = {t["id"]: t for t in transcript}
    seen = {normalize_key(t) for t in avoid}
    text_type = settings["text_type"]
    allowed = set(allowed_anchors(text_type, analysis.get("scenes", []), transcript))
    out: list[dict] = []
    wrong_language = 0

    items = raw.get("suggestions") if isinstance(raw, dict) else None
    for item in items if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        text = clean_text(item.get("text"))
        key = normalize_key(text)
        if not text or not key or key in seen:
            continue
        if not matches_language(text, settings["language"]):
            wrong_language += 1
            continue
        anchor = str(item.get("anchor") or "")
        if settings.get("anchor") in allowed:
            anchor = settings["anchor"]  # Regenerating for one specific scene/line.
        elif anchor not in allowed:
            if text_type not in FIXED_ANCHOR:
                continue  # Ungrounded: the model pointed at a scene/line that doesn't exist.
            anchor = FIXED_ANCHOR[text_type]
        seen.add(key)
        anchor, anchor_label, start, end = resolve_timing(anchor, duration, scenes, lines)
        out.append({
            "id": f"suggestion_{uuid.uuid4().hex[:8]}",
            "text": text,
            "category": text_type,
            "category_label": TEXT_TYPES[text_type],
            "start": start,
            "end": end,
            "anchor": anchor,
            "scene": anchor_label,
            "style": settings["style"],
            "template": STYLE_TEMPLATES[settings["style"]],
            "language": settings["language"],
            "reason": clean_text(item.get("reason"))[:200] or None,
        })
        if len(out) >= settings["count"]:
            break
    return out, wrong_language
