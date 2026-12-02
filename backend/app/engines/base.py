"""Standardized transcription result.

The engine normalizes its output into `EngineResult`. Fields it does not
genuinely provide stay None/empty – nothing is estimated or invented.
"""

import re
import unicodedata
from dataclasses import asdict, dataclass, field


@dataclass
class EngineWord:
    text: str
    start: float
    end: float
    probability: float | None = None  # only when the engine supplies it


@dataclass
class EngineSegment:
    start: float | None
    end: float | None
    text: str
    words: list[EngineWord] = field(default_factory=list)


@dataclass
class EngineResult:
    engine: str  # "faster-whisper"
    model: str | None
    status: str = "ok"  # "ok" | "failed"
    language: str | None = None
    language_source: str = "not_reported"  # auto | manual | mixed | hint | not_reported
    language_probability: float | None = None
    text: str = ""
    segments: list[EngineSegment] = field(default_factory=list)
    duration: float | None = None
    word_timestamps: bool = False
    processing_seconds: float = 0.0
    error: dict | None = None
    warnings: list[str] = field(default_factory=list)
    settings: dict = field(default_factory=dict)
    script_profile: dict = field(default_factory=dict)

    def to_dict(self) -> dict:
        data = asdict(self)
        data["word_count"] = sum(len(s.words) for s in self.segments) or len(self.text.split())
        return data


def failed(engine: str, model: str | None, code: str, message: str, seconds: float = 0.0, settings: dict | None = None) -> EngineResult:
    return EngineResult(engine=engine, model=model, status="failed", error={"code": code, "message": message},
                        processing_seconds=round(seconds, 2), settings=settings or {})


_TAMIL = re.compile(r"[஀-௿]")
_LATIN = re.compile(r"[A-Za-z]")


def script_profile(text: str) -> dict:
    """Observed share of Tamil-script vs Latin-script letters (a measurement, not a language guess)."""
    letters = [c for c in text if unicodedata.category(c).startswith(("L", "M"))]
    if not letters:
        return {"tamil": 0.0, "latin": 0.0, "other": 0.0}
    tamil = sum(1 for c in letters if _TAMIL.match(c))
    latin = sum(1 for c in letters if _LATIN.match(c))
    n = len(letters)
    return {"tamil": round(tamil / n, 3), "latin": round(latin / n, 3), "other": round((n - tamil - latin) / n, 3)}
