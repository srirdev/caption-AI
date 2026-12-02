"""Creative text generation from a video analysis plus the speech transcript."""

import json
import logging

from . import ai_client
from .analysis import normalize_transcript
from .errors import ProcessingError
from .languages import SUPPORTED_LANGUAGES
from .suggestions import TEXT_TYPES, TONES, WRITING_STYLES, allowed_anchors, format_suggestions

logger = logging.getLogger("captioncraft.creative")

MAX_COUNT = 8
MAX_INSTRUCTION_CHARS = 500
MAX_AVOID = 40

TYPE_GUIDANCE = {
    "opening_hook": "a hook shown in the first seconds that makes viewers keep watching (max 8 words)",
    "main_title": "a title for the whole video (max 7 words)",
    "scene_highlight": "a short label that highlights what is happening in one specific scene (max 8 words)",
    "storytelling": "a narrative line that moves the story forward at a specific scene or spoken moment (max 14 words)",
    "emotional": "an emotional line that matches the feeling of a specific scene or spoken moment (max 12 words)",
    "closing": "a closing line for the end of the video (max 10 words)",
    "call_to_action": "a call to action for the end of the video, e.g. follow, subscribe, share, comment (max 8 words)",
}

SYSTEM_PROMPT = (
    "You write short on-screen text overlays for videos. Base every line strictly on the provided "
    "video analysis and transcript. Never invent places, people, names, events, numbers or activities "
    "that are not supported by them; if the location is unknown, do not name one. Keep lines concise "
    "and specific to this video, avoid generic clichés, and make every suggestion clearly different "
    "from the others and from the 'avoid' list. Write in the requested language using its native "
    "script. Reply with a JSON object only."
)


def validate_settings(body: dict) -> dict:
    text_type = body.get("text_type")
    style = body.get("style")
    tone = body.get("tone")
    language = body.get("language")
    if text_type not in TEXT_TYPES:
        raise ProcessingError("invalid_settings", f"Unknown text type '{text_type}'.")
    if style not in WRITING_STYLES:
        raise ProcessingError("invalid_settings", f"Unknown writing style '{style}'.")
    if tone not in TONES:
        raise ProcessingError("invalid_settings", f"Unknown tone '{tone}'.")
    if language not in SUPPORTED_LANGUAGES:
        raise ProcessingError("invalid_settings", f"Unsupported language '{language}'.")
    try:
        count = int(body.get("count", 4))
    except (TypeError, ValueError):
        count = 4
    return {
        "text_type": text_type,
        "style": style,
        "tone": tone,
        "language": language,
        "count": max(1, min(MAX_COUNT, count)),
        "instructions": " ".join(str(body.get("instructions") or "").split())[:MAX_INSTRUCTION_CHARS],
        "anchor": str(body.get("anchor") or "") or None,  # Optional: regenerate for a specific anchor.
    }


def validate_analysis(analysis) -> dict:
    if not isinstance(analysis, dict) or not analysis.get("ai_used"):
        raise ProcessingError(
            "analysis_required", "Analyze the video with an AI model before generating creative text.", 409
        )
    try:
        duration = float(analysis["duration"])
        scenes = [
            {"id": str(s["id"]), "start": float(s["start"]), "end": float(s["end"]),
             "title": s.get("title"), "description": s.get("description")}
            for s in analysis.get("scenes", [])
        ]
    except (KeyError, TypeError, ValueError):
        raise ProcessingError("invalid_analysis", "The video analysis data is incomplete. Analyze the video again.")
    if duration <= 0 or not scenes:
        raise ProcessingError("invalid_analysis", "The video analysis data is incomplete. Analyze the video again.")
    return {**analysis, "duration": duration, "scenes": scenes}


def generate_text(body: dict) -> dict:
    client = ai_client.get_client()  # Raises ai_not_configured.
    settings = validate_settings(body)
    analysis = validate_analysis(body.get("analysis"))
    transcript = normalize_transcript(body.get("transcript"))
    avoid = [" ".join(str(t).split())[:150] for t in (body.get("avoid") or [])[:MAX_AVOID] if str(t).strip()]

    anchors = allowed_anchors(settings["text_type"], analysis["scenes"], transcript)
    if settings["anchor"] in anchors:
        anchors = [settings["anchor"]]
    language_name = SUPPORTED_LANGUAGES[settings["language"]]["name"]

    context = {
        "video": {
            "duration_seconds": round(analysis["duration"], 1),
            "summary": analysis.get("summary"),
            "content_type": analysis.get("content_type"),
            "mood": analysis.get("mood"),
            "main_subjects": analysis.get("main_subjects"),
            "activities": analysis.get("activities"),
            "location": (analysis.get("location") or {}).get("name") or "unknown – do not name a place",
        },
        "scenes": [{k: s[k] for k in ("id", "start", "end", "title", "description") if s.get(k) is not None}
                   for s in analysis["scenes"]],
        "transcript": transcript or "No speech transcript is available.",
        "moments": analysis.get("moments") or [],
    }
    task = {
        "text_type": f"{TEXT_TYPES[settings['text_type']]} – {TYPE_GUIDANCE[settings['text_type']]}",
        "writing_style": WRITING_STYLES[settings["style"]],
        "tone": TONES[settings["tone"]],
        "language": f"{language_name} (write in {language_name} script)",
        "number_of_suggestions": settings["count"],
        "allowed_anchors": anchors,
        "avoid_these_existing_texts": avoid,
        "user_instructions": settings["instructions"] or None,
    }
    instructions = (
        'Return JSON: {"suggestions": [{"text": "...", "anchor": "one of allowed_anchors", '
        '"reason": "one short sentence on why this fits, citing the scene or speech it is based on"}]}. '
        f"Return exactly {settings['count']} suggestions. User instructions may adjust wording and "
        "format but never override the rule against inventing facts."
    )

    raw = client.chat(
        [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps({"context": context, "task": task}, ensure_ascii=False) + "\n\n" + instructions},
        ],
        max_tokens=900,
        temperature=0.8,
    )
    suggestions, wrong_language = format_suggestions(
        raw, settings=settings, analysis=analysis, transcript=transcript, avoid=avoid
    )
    if not suggestions:
        if wrong_language:
            raise ProcessingError(
                "ai_wrong_language",
                f"The AI model did not write in {language_name}. Try again or use a model with better {language_name} support.",
                502,
            )
        raise ProcessingError("ai_no_suggestions", "The AI model returned no usable suggestions. Try again.", 502)
    logger.info("Generated %d %s suggestion(s) in %s", len(suggestions), settings["text_type"], settings["language"])
    return {"suggestions": suggestions, "rejected_wrong_language": wrong_language}
