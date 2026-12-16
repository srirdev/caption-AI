"""Languages the product supports. Whisper codes are ISO 639-1."""

SUPPORTED_LANGUAGES = {
    "en": {"name": "English", "native": "English"},
    "ta": {"name": "Tamil", "native": "தமிழ்"},
    "hi": {"name": "Hindi", "native": "हिन्दी"},
    "ml": {"name": "Malayalam", "native": "മലയാളം"},
    "te": {"name": "Telugu", "native": "తెలుగు"},
    "kn": {"name": "Kannada", "native": "ಕನ್ನಡ"},
}

AUTO = "auto"
MIXED = "mixed"
# Same speech written fully in English letters: Tamil romanized ("pannunga"), English spelled normally.
MIXED_LATIN = "mixed-latin"
MIXED_MODES = (MIXED, MIXED_LATIN)


def normalize_language(value: str | None) -> str | None:
    """Returns a supported language code, None for auto-detect, or raises ValueError."""
    code = (value or AUTO).strip().lower()
    if code == AUTO:
        return None
    if code in MIXED_MODES:
        return code
    if code not in SUPPORTED_LANGUAGES:
        raise ValueError(code)
    return code


def language_name(code: str | None) -> str | None:
    if code is None:
        return None
    info = SUPPORTED_LANGUAGES.get(code)
    return info["name"] if info else code
