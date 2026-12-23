import hashlib
import json
import math
from pathlib import Path

from . import config
from .errors import ProcessingCancelled, ProcessingError
from .evaluation.metrics import edit_counts
from .evaluation.normalize import normalize_tokens


def opening_comparison(captions, review):
    """Score only the covered interval, before inserting any reviewed lines."""
    through = review["through"]
    predicted = []
    for caption in captions:
        if caption["start"] >= through:
            continue
        if caption["end"] <= through:
            predicted.append(caption["text"])
        elif caption["words"]:
            predicted.extend(w["text"] for w in caption["words"] if (w["start"] + w["end"]) / 2 < through)
        else:
            return None
    expected = " ".join(line["text"] for line in review["lines"])
    actual = " ".join(predicted)
    reference = normalize_tokens(expected)
    hypothesis = normalize_tokens(actual)
    if not reference or max(len(reference), len(hypothesis)) > 1000:
        return None
    errors = sum(edit_counts(reference, hypothesis))
    return {"through": through, "expected": expected, "actual": actual,
            "errors": errors, "reference_words": len(reference), "wer": errors / len(reference)}


def opening_for(path: Path, cancel):
    directory = config.BACKEND_DIR / "reviews"
    if not directory.is_dir():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as media:
        while block := media.read(1024 * 1024):
            if cancel.is_set():
                raise ProcessingCancelled()
            digest.update(block)
    review = directory / f"{digest.hexdigest()}.json"
    if not review.is_file():
        return None
    try:
        return json.loads(review.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise ProcessingError("invalid_review", "Check the local caption review or turn off reviewed openings.") from error


def apply_opening(captions, review, duration):
    reviewed = []
    previous = 0
    try:
        boundary = review["through"]
        if not 0 < boundary <= duration or not review["lines"]:
            raise ValueError
        for line in review["lines"]:
            times = line["times"]
            tokens = line["text"].split()
            if (not tokens or len(times) != len(tokens) + 1 or not previous <= times[0] < times[-1] <= boundary
                    or not all(math.isfinite(value) for value in times)
                    or any(left >= right for left, right in zip(times, times[1:]))
                    or any(char.isalpha() and not char.isascii() for char in line["text"])):
                raise ValueError
            words = [{"text": token, "start": start, "end": end, "estimated": True, "probability": None}
                     for token, start, end in zip(tokens, times, times[1:])]
            reviewed.append({"text": line["text"], "start": times[0], "end": times[-1],
                             "words": words, "source": "reviewed"})
            previous = times[-1]
    except (KeyError, TypeError, ValueError, AttributeError) as error:
        raise ProcessingError("invalid_review", "Check the reviewed text and word times or turn off reviewed openings.") from error

    for caption in captions:
        if caption["end"] <= boundary:
            continue
        if caption["start"] < boundary:
            if not caption["words"]:
                raise ProcessingError("review_alignment", "Enable word timing or turn off reviewed openings.")
            words = [word for word in caption["words"] if (word["start"] + word["end"]) / 2 >= boundary]
            if not words:
                continue
            words[0] = {**words[0], "start": max(boundary, words[0]["start"])}
            caption = {**caption, "words": words, "start": words[0]["start"],
                       "text": " ".join(word["text"] for word in words)}
        reviewed.append(caption)
    return [{**caption, "id": f"caption_{index:03d}"} for index, caption in enumerate(reviewed, 1)]
