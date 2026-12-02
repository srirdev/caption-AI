"""Render specification v1 – the contract between the editor and the exporter.

The editor (src/utils/renderSpec.js) builds this by laying out every caption
and text overlay with the *same* React component and CSS as the live preview,
offscreen, at the exact output resolution, and reading back the browser's
own measurements and computed styles. The backend therefore never re-derives
line breaks, sizes or positions – it only draws what the preview drew.

{
  "version": 1,
  "output": {"width": int, "height": int},       # frame the layout was measured in (px)
  "items": [                                      # z-order: later items draw on top
    {
      "id": str, "kind": "caption" | "overlay",
      "start": s, "end": s,                       # animation reference times
      "windows": [[s, e], ...],                   # when the item is on screen
      "animation": {"type", "duration", "delay", "intensity", "fadeOut"},
      "activeWord": bool,                         # word-by-word highlight enabled
      "emPx": px,                                 # caption font-size (for em translations)
      "origin": [x, y],                           # transform origin (50% / 60% of the box)
      "box": {"x", "y", "w", "h", "radius", "background": rgba | null},
      "words": [
        {
          "text": str, "graphemes": [str, ...],   # rendered text (after text-transform)
          "start": s | null, "end": s | null,     # engine word timing, if valid
          "x", "y", "w", "h",                     # word box incl. padding (px)
          "penX", "baseline",                     # glyph origin and baseline (px)
          "font": {"family": str, "weight": int, "italic": bool},
          "sizePx", "letterSpacingPx", "underline": bool,
          "color": rgba, "background": rgba | null, "radius": px,
          "stroke": {"width": px, "color": rgba} | null,
          "shadows": [{"x", "y", "blur", "color": rgba}],
          "active": {"color": rgba, "background": rgba | null, "scale": float} | null
        }
      ]
    }
  ]
}
rgba = [r, g, b, a] with r/g/b 0-255 and a 0-1.
"""

import math

from .. import config
from ..errors import ProcessingError
from .animation import ENTRANCES

SPEC_VERSION = 1
ANIMATION_TYPES = ENTRANCES | {"none", "fadeOut", "typewriter", "wordReveal", "karaoke"}
MAX_WORDS_PER_ITEM = 300
MAX_TEXT_CHARS = 200
MAX_SHADOWS = 4


def _bad(message: str) -> ProcessingError:
    return ProcessingError("invalid_render_spec", f"Invalid render specification: {message}", 422)


def _num(value, name: str, lo: float = -1e6, hi: float = 1e6) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise _bad(f"{name} must be a number")
    if not math.isfinite(number):
        raise _bad(f"{name} must be finite")
    return min(hi, max(lo, number))


def _opt_num(value, name: str, lo: float = -1e6, hi: float = 1e6) -> float | None:
    return None if value is None else _num(value, name, lo, hi)


def _rgba(value, name: str, optional: bool = False):
    if value is None and optional:
        return None
    if not isinstance(value, (list, tuple)) or len(value) != 4:
        raise _bad(f"{name} must be [r, g, b, a]")
    r, g, b = (int(round(_num(v, name, 0, 255))) for v in value[:3])
    a = _num(value[3], name, 0, 1)
    if optional and a == 0:
        return None
    return (r, g, b, a)


def _text(value, name: str, limit: int = MAX_TEXT_CHARS) -> str:
    if not isinstance(value, str):
        raise _bad(f"{name} must be text")
    return value[:limit]


def validate_spec(raw) -> dict:
    if not isinstance(raw, dict) or raw.get("version") != SPEC_VERSION:
        raise _bad(f"unsupported version (expected {SPEC_VERSION})")
    output = raw.get("output") or {}
    width = int(_num(output.get("width"), "output.width", 16, 8192))
    height = int(_num(output.get("height"), "output.height", 16, 8192))
    items_raw = raw.get("items")
    if not isinstance(items_raw, list):
        raise _bad("items must be a list")
    if len(items_raw) > config.MAX_RENDER_ITEMS:
        raise _bad(f"too many captions and overlays (max {config.MAX_RENDER_ITEMS})")

    items = []
    for index, item in enumerate(items_raw):
        if not isinstance(item, dict):
            raise _bad(f"items[{index}] must be an object")
        where = f"items[{index}]"
        animation = item.get("animation") or {}
        kind = animation.get("type")
        if kind not in ANIMATION_TYPES:
            raise _bad(f"{where}.animation.type '{kind}' is not supported")
        windows = []
        for w in item.get("windows") or []:
            if isinstance(w, (list, tuple)) and len(w) == 2:
                s, e = _num(w[0], f"{where}.windows", 0, 1e6), _num(w[1], f"{where}.windows", 0, 1e6)
                if e > s:
                    windows.append((s, e))
        words_raw = item.get("words") or []
        if not isinstance(words_raw, list) or len(words_raw) > MAX_WORDS_PER_ITEM:
            raise _bad(f"{where}.words must be a list of at most {MAX_WORDS_PER_ITEM} words")
        box = item.get("box") or {}
        words = []
        for wi, w in enumerate(words_raw):
            ww = f"{where}.words[{wi}]"
            if not isinstance(w, dict):
                raise _bad(f"{ww} must be an object")
            font = w.get("font") or {}
            stroke = w.get("stroke")
            active = w.get("active")
            graphemes = w.get("graphemes")
            text = _text(w.get("text"), f"{ww}.text")
            if not isinstance(graphemes, list) or "".join(map(str, graphemes)) != text:
                graphemes = list(text)
            words.append({
                "text": text,
                "graphemes": [str(g) for g in graphemes],
                "start": _opt_num(w.get("start"), f"{ww}.start", 0, 1e6),
                "end": _opt_num(w.get("end"), f"{ww}.end", 0, 1e6),
                "x": _num(w.get("x"), f"{ww}.x"), "y": _num(w.get("y"), f"{ww}.y"),
                "w": _num(w.get("w"), f"{ww}.w", 0), "h": _num(w.get("h"), f"{ww}.h", 0),
                "penX": _num(w.get("penX"), f"{ww}.penX"), "baseline": _num(w.get("baseline"), f"{ww}.baseline"),
                "font": {
                    "family": _text(font.get("family") or "Poppins", f"{ww}.font.family", 60),
                    "weight": int(_num(font.get("weight", 400), f"{ww}.font.weight", 100, 1000)),
                    "italic": bool(font.get("italic")),
                },
                "sizePx": _num(w.get("sizePx"), f"{ww}.sizePx", 1, 2000),
                "letterSpacingPx": _num(w.get("letterSpacingPx", 0), f"{ww}.letterSpacingPx", -200, 500),
                "underline": bool(w.get("underline")),
                "color": _rgba(w.get("color"), f"{ww}.color"),
                "background": _rgba(w.get("background"), f"{ww}.background", optional=True),
                "radius": _num(w.get("radius", 0), f"{ww}.radius", 0, 1000),
                "stroke": (
                    {"width": _num(stroke.get("width"), f"{ww}.stroke.width", 0, 200), "color": _rgba(stroke.get("color"), f"{ww}.stroke.color")}
                    if isinstance(stroke, dict) and _num(stroke.get("width", 0), f"{ww}.stroke.width", 0, 200) > 0
                    else None
                ),
                "shadows": [
                    {"x": _num(s.get("x"), "shadow.x"), "y": _num(s.get("y"), "shadow.y"),
                     "blur": _num(s.get("blur", 0), "shadow.blur", 0, 500), "color": _rgba(s.get("color"), "shadow.color")}
                    for s in (w.get("shadows") or [])[:MAX_SHADOWS] if isinstance(s, dict)
                ],
                "active": (
                    {"color": _rgba(active.get("color"), f"{ww}.active.color"),
                     "background": _rgba(active.get("background"), f"{ww}.active.background", optional=True),
                     "scale": _num(active.get("scale", 1), f"{ww}.active.scale", 0.1, 5)}
                    if isinstance(active, dict) else None
                ),
            })
        origin = item.get("origin") or [0, 0]
        items.append({
            "id": _text(str(item.get("id", index)), f"{where}.id", 40),
            "kind": "overlay" if item.get("kind") == "overlay" else "caption",
            "start": _num(item.get("start"), f"{where}.start", 0, 1e6),
            "end": _num(item.get("end"), f"{where}.end", 0, 1e6),
            "windows": windows,
            "animation": {
                "type": kind,
                "duration": _num(animation.get("duration", 0.3), f"{where}.animation.duration", 0, 30),
                "delay": _num(animation.get("delay", 0), f"{where}.animation.delay", 0, 30),
                "intensity": _num(animation.get("intensity", 1), f"{where}.animation.intensity", 0, 5),
                "fadeOut": bool(animation.get("fadeOut")),
            },
            "activeWord": bool(item.get("activeWord")),
            "emPx": _num(item.get("emPx"), f"{where}.emPx", 1, 2000),
            "origin": (_num(origin[0], f"{where}.origin"), _num(origin[1], f"{where}.origin")),
            "box": {
                "x": _num(box.get("x", 0), f"{where}.box.x"), "y": _num(box.get("y", 0), f"{where}.box.y"),
                "w": _num(box.get("w", 0), f"{where}.box.w", 0), "h": _num(box.get("h", 0), f"{where}.box.h", 0),
                "radius": _num(box.get("radius", 0), f"{where}.box.radius", 0, 1000),
                "background": _rgba(box.get("background"), f"{where}.box.background", optional=True),
            },
            "words": words,
        })
    return {"version": SPEC_VERSION, "output": {"width": width, "height": height}, "items": items}


def scale_spec(spec: dict, factor: float) -> dict:
    """Uniformly rescales pixel values (used if the measured frame differs from the render frame)."""
    if abs(factor - 1) < 1e-6:
        return spec
    px_word = ("x", "y", "w", "h", "penX", "baseline", "sizePx", "letterSpacingPx", "radius")
    for item in spec["items"]:
        item["emPx"] *= factor
        item["origin"] = (item["origin"][0] * factor, item["origin"][1] * factor)
        for key in ("x", "y", "w", "h", "radius"):
            item["box"][key] *= factor
        for word in item["words"]:
            for key in px_word:
                word[key] *= factor
            if word["stroke"]:
                word["stroke"]["width"] *= factor
            for shadow in word["shadows"]:
                shadow["x"] *= factor
                shadow["y"] *= factor
                shadow["blur"] *= factor
    return spec
