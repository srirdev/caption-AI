"""Turns Whisper segments into on-screen caption segments.

Whisper segments can be long (up to ~30 s). When real word timestamps are
available, segments are re-chunked at word boundaries into readable captions.
Every timestamp comes from the engine; nothing is interpolated. Without word
timestamps the original segment is kept as one caption with an empty `words`
list.
"""

from .transcriber import TranscribedSegment, TranscribedWord

MAX_CHARS = 64
MAX_DURATION = 6.0
MAX_WORD_GAP = 1.0
MIN_CAPTION_DURATION = 0.3

SENTENCE_END = (".", "?", "!", "。", "।", "॥", "…")
CLAUSE_END = (",", ";", ":", "،", "、")


def _round(value: float) -> float:
    return round(value, 3)


def _group_text(words: list[TranscribedWord]) -> str:
    # Whisper words carry their own leading spaces.
    return "".join(w.text for w in words).strip()


def _split_sentences(words: list[TranscribedWord]) -> list[list[TranscribedWord]]:
    """Groups words into sentences, also breaking on long pauses."""
    sentences: list[list[TranscribedWord]] = []
    current: list[TranscribedWord] = []
    for word in words:
        if current and word.start - current[-1].end > MAX_WORD_GAP:
            sentences.append(current)
            current = []
        current.append(word)
        if word.text.strip().endswith(SENTENCE_END):
            sentences.append(current)
            current = []
    if current:
        sentences.append(current)
    return sentences


def _fits(words: list[TranscribedWord]) -> bool:
    return len(_group_text(words)) <= MAX_CHARS and words[-1].end - words[0].start <= MAX_DURATION


def _balanced_split(words: list[TranscribedWord]) -> list[list[TranscribedWord]]:
    """Recursively halves a long sentence at the most even word boundary, preferring commas."""
    if len(words) <= 1 or _fits(words):
        return [words]

    total = len(_group_text(words))
    best_index, best_score = 1, float("inf")
    for index in range(1, len(words)):
        score = abs(len(_group_text(words[:index])) - total / 2)
        if words[index - 1].text.strip().endswith(CLAUSE_END):
            score -= total * 0.15
        if score < best_score:
            best_index, best_score = index, score

    return _balanced_split(words[:best_index]) + _balanced_split(words[best_index:])


def _chunk_words(words: list[TranscribedWord]) -> list[list[TranscribedWord]]:
    groups: list[list[TranscribedWord]] = []
    for sentence in _split_sentences(words):
        groups.extend(_balanced_split(sentence))
    return groups


def build_captions(segments: list[TranscribedSegment], duration: float) -> list[dict]:
    raw: list[dict] = []

    for segment in segments:
        words = [w for w in segment.words if w.text.strip()]
        if words:
            for group in _chunk_words(words):
                raw.append(
                    {
                        "start": group[0].start,
                        "end": group[-1].end,
                        "text": _group_text(group),
                        "words": [
                            {
                                "text": w.text.strip(),
                                "start": _round(w.start),
                                "end": _round(w.end),
                                # None when the engine gives no confidence for this word.
                                "probability": round(w.probability, 3) if w.probability is not None else None,
                            }
                            for w in group
                        ],
                    }
                )
        elif segment.text.strip():
            raw.append(
                {"start": segment.start, "end": segment.end, "text": segment.text.strip(), "words": []}
            )

    raw.sort(key=lambda c: c["start"])

    captions: list[dict] = []
    for index, item in enumerate(raw):
        start = max(0.0, min(item["start"], duration))
        end = max(0.0, min(item["end"], duration))
        if end - start < MIN_CAPTION_DURATION:
            end = min(start + MIN_CAPTION_DURATION, duration)

        # Don't overlap the next caption.
        if index + 1 < len(raw):
            next_start = raw[index + 1]["start"]
            if end > next_start > start:
                end = next_start

        if end <= start:
            continue

        captions.append(
            {
                "id": f"caption_{len(captions) + 1:03d}",
                "start": _round(start),
                "end": _round(end),
                "text": item["text"],
                "words": item["words"],
                "source": "ai",
            }
        )

    return captions
