"""Python port of src/utils/captionAnimation.js (computeCaptionFrame).

Keep the two in sync: the export samples this at every output frame so
animations follow exactly the same curves, timing and word logic as the
editor preview. Only the non-"settled" (playback) path is needed here.
"""

import math
from dataclasses import dataclass

ENTRANCES = {"fadeIn", "pop", "bounce", "zoomIn", "slideUp", "slideDown"}
WORD_REVEAL_FADE = 0.18
UPCOMING_OPACITY = 0.55


def clamp01(v: float) -> float:
    return min(1.0, max(0.0, v))


def ease_out_cubic(p: float) -> float:
    return 1 - (1 - p) ** 3


def ease_out_back(p: float) -> float:
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2


def ease_out_bounce(p: float) -> float:
    n, d = 7.5625, 2.75
    if p < 1 / d:
        return n * p * p
    if p < 2 / d:
        p -= 1.5 / d
        return n * p * p + 0.75
    if p < 2.5 / d:
        p -= 2.25 / d
        return n * p * p + 0.9375
    p -= 2.625 / d
    return n * p * p + 0.984375


@dataclass(frozen=True)
class WordFrame:
    state: str | None  # 'active' | 'past' | 'future' | None
    opacity: float
    translate: float  # em of the word's font size, downwards
    chars: int | None  # visible graphemes (typewriter) or None = all


@dataclass(frozen=True)
class Frame:
    opacity: float
    scale: float
    translate_y: float  # em of the caption font size
    words: tuple[WordFrame, ...]


def compute_frame(t: float, start: float, end: float, words: list[dict], animation: dict, active_word: bool) -> Frame:
    """words: [{"start": float|None, "end": float|None, "graphemes": int}]"""
    kind = animation["type"]
    duration = animation["duration"]
    delay = animation["delay"]
    k = animation.get("intensity", 1)
    fade_out = animation.get("fadeOut", False)
    T = t - start
    D = end - start
    d = max(duration, 0.01)

    opacity, scale, translate_y = 1.0, 1.0, 0.0
    if kind in ENTRANCES:
        if T < delay:
            opacity = 0.0
        else:
            p = clamp01((T - delay) / d)
            if kind == "fadeIn":
                opacity = ease_out_cubic(p)
            elif kind == "pop":
                scale = 1 - 0.4 * k + 0.4 * k * ease_out_back(p)
                opacity = clamp01(p * 3)
            elif kind == "bounce":
                translate_y = -(1 - ease_out_bounce(p)) * 0.9 * k
                opacity = clamp01(p * 4)
            elif kind == "zoomIn":
                scale = 1 - 0.55 * k + 0.55 * k * ease_out_cubic(p)
                opacity = ease_out_cubic(p)
            elif kind == "slideUp":
                translate_y = (1 - ease_out_cubic(p)) * 1.2 * k
                opacity = ease_out_cubic(p)
            elif kind == "slideDown":
                translate_y = -(1 - ease_out_cubic(p)) * 1.2 * k
                opacity = ease_out_cubic(p)
    elif delay > 0 and T < delay and kind != "fadeOut":
        opacity = 0.0

    if kind == "fadeOut" or fade_out:
        opacity *= clamp01((D - T) / d)

    timed = bool(words) and all(w.get("start") is not None for w in words)
    highlight_active = timed and (active_word or kind == "karaoke")
    active_index = -1
    if highlight_active:
        for i, w in enumerate(words):
            if t >= w["start"]:
                active_index = i
            else:
                break

    typed_budget = None
    if kind == "typewriter" and not timed:
        total = sum(w["graphemes"] for w in words)
        typed_budget = 0 if T < delay else math.floor(total * clamp01((T - delay) / d) + 1e-6)

    frames = []
    for i, w in enumerate(words):
        state = None
        if highlight_active:
            state = "active" if i == active_index else "past" if i < active_index else "future"
        word_opacity, translate = 1.0, 0.0
        if kind == "karaoke" and state == "future":
            word_opacity = UPCOMING_OPACITY
        if kind == "wordReveal":
            reveal_at = w["start"] if timed else start + delay + (i * d) / len(words)
            p = clamp01((t - reveal_at) / WORD_REVEAL_FADE)
            word_opacity = p
            translate = (1 - ease_out_cubic(p)) * 0.35 * k
        chars = None
        if kind == "typewriter":
            if timed:
                length = max(w["end"] - w["start"], 0.05)
                chars = 0 if t < w["start"] else math.ceil(w["graphemes"] * clamp01((t - w["start"]) / length))
            else:
                chars = min(w["graphemes"], typed_budget)
                typed_budget -= chars
        frames.append(WordFrame(state, word_opacity, translate, chars))

    return Frame(opacity, scale, translate_y, tuple(frames))


def quantize(frame: Frame) -> tuple:
    """A hashable, rounded version used to merge consecutive identical frames into one event."""
    return (
        round(frame.opacity, 3),
        round(frame.scale, 4),
        round(frame.translate_y, 4),
        tuple((w.state if w.state == "active" else None, round(w.opacity, 3), round(w.translate, 4), w.chars) for w in frame.words),
    )
