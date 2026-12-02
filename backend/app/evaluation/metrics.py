"""Accuracy metrics against a manually corrected reference transcript.

Nothing here invents a reference: every metric needs reference text that a
person provided. Without one, accuracy is reported as unavailable.
"""

from dataclasses import asdict, dataclass, field

from .normalize import normalize_text, normalize_tokens


def align(ref: list, hyp: list) -> list[tuple[str, int | None, int | None]]:
    """Levenshtein alignment with backtrace.

    Returns ops (kind, ref_index, hyp_index) with kind in
    equal | substitute | delete (ref word missing) | insert (extra hyp word).
    Ties prefer substitution, then deletion, then insertion (standard).
    """
    n, m = len(ref), len(hyp)
    dist = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(1, n + 1):
        dist[i][0] = i
    for j in range(1, m + 1):
        dist[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            cost = 0 if ref[i - 1] == hyp[j - 1] else 1
            dist[i][j] = min(dist[i - 1][j - 1] + cost, dist[i - 1][j] + 1, dist[i][j - 1] + 1)
    ops = []
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and dist[i][j] == dist[i - 1][j - 1] + (0 if ref[i - 1] == hyp[j - 1] else 1):
            ops.append(("equal" if ref[i - 1] == hyp[j - 1] else "substitute", i - 1, j - 1))
            i, j = i - 1, j - 1
        elif i > 0 and dist[i][j] == dist[i - 1][j] + 1:
            ops.append(("delete", i - 1, None))
            i -= 1
        else:
            ops.append(("insert", None, j - 1))
            j -= 1
    ops.reverse()
    return ops


def edit_counts(ref: list, hyp: list) -> tuple[int, int, int]:
    """(substitutions, deletions, insertions) of a minimal edit, in O(len(hyp)) memory.

    Same tie-breaking as `align` (substitute, then delete, then insert), used
    for character-level CER where a full backtrace table would be too large.
    """
    prev = [(j, 0, 0, j) for j in range(len(hyp) + 1)]  # (cost, S, D, I)
    for i in range(1, len(ref) + 1):
        cur = [(i, 0, i, 0)]
        r = ref[i - 1]
        for j in range(1, len(hyp) + 1):
            diag = prev[j - 1]
            if r == hyp[j - 1]:
                best = diag
            else:
                best = (diag[0] + 1, diag[1] + 1, diag[2], diag[3])
            up = prev[j]
            if up[0] + 1 < best[0]:
                best = (up[0] + 1, up[1], up[2] + 1, up[3])
            left = cur[j - 1]
            if left[0] + 1 < best[0]:
                best = (left[0] + 1, left[1], left[2], left[3] + 1)
            cur.append(best)
        prev = cur
    _cost, s, d, i = prev[-1]
    return s, d, i


@dataclass
class ErrorCounts:
    reference_length: int
    substitutions: int
    deletions: int
    insertions: int
    rate: float | None  # (S + D + I) / N, None if the reference is empty

    @staticmethod
    def from_ops(ops, reference_length: int) -> "ErrorCounts":
        s = sum(1 for k, *_ in ops if k == "substitute")
        d = sum(1 for k, *_ in ops if k == "delete")
        ins = sum(1 for k, *_ in ops if k == "insert")
        rate = round((s + d + ins) / reference_length, 4) if reference_length else None
        return ErrorCounts(reference_length, s, d, ins, rate)


@dataclass
class Evaluation:
    wer: float | None
    cer: float | None
    words: ErrorCounts
    characters: ErrorCounts
    missing_words: list[str] = field(default_factory=list)
    extra_words: list[str] = field(default_factory=list)
    substituted: list[tuple[str, str]] = field(default_factory=list)
    language_expected: str | None = None
    language_reported: str | None = None
    language_error: bool | None = None  # None when the engine reports no language or none is expected
    timestamp_deviation: dict | None = None

    def to_dict(self) -> dict:
        return asdict(self)


def timestamp_deviation(reference_words: list[dict], hyp_words: list[dict]) -> dict | None:
    """Start/end deviation (s) for words both transcripts agree on; needs reference word timings."""
    ref = [w for w in reference_words or [] if w.get("start") is not None and w.get("end") is not None]
    hyp = [w for w in hyp_words or [] if w.get("start") is not None]
    if not ref or not hyp:
        return None
    ref_tokens = [normalize_text(w["text"]) for w in ref]
    hyp_tokens = [normalize_text(w["text"]) for w in hyp]
    deltas_start, deltas_end = [], []
    for kind, ri, hi in align(ref_tokens, hyp_tokens):
        if kind == "equal":
            deltas_start.append(abs(hyp[hi]["start"] - ref[ri]["start"]))
            if hyp[hi].get("end") is not None:
                deltas_end.append(abs(hyp[hi]["end"] - ref[ri]["end"]))
    if not deltas_start:
        return None
    deltas_start.sort()
    return {
        "matched_words": len(deltas_start),
        "mean_start_error": round(sum(deltas_start) / len(deltas_start), 3),
        "median_start_error": round(deltas_start[len(deltas_start) // 2], 3),
        "max_start_error": round(deltas_start[-1], 3),
        "mean_end_error": round(sum(deltas_end) / len(deltas_end), 3) if deltas_end else None,
    }


def evaluate(reference: str, hypothesis: str, *, expected_language: str | None = None,
             reported_language: str | None = None, reference_words: list[dict] | None = None,
             hypothesis_words: list[dict] | None = None) -> Evaluation:
    ref_words, hyp_words = normalize_tokens(reference), normalize_tokens(hypothesis)
    word_ops = align(ref_words, hyp_words)
    ref_chars, hyp_chars = list(normalize_text(reference)), list(normalize_text(hypothesis))
    words = ErrorCounts.from_ops(word_ops, len(ref_words))
    cs, cd, ci = edit_counts(ref_chars, hyp_chars)
    chars = ErrorCounts(len(ref_chars), cs, cd, ci, round((cs + cd + ci) / len(ref_chars), 4) if ref_chars else None)

    language_error = None
    if expected_language and expected_language != "mixed" and reported_language:
        language_error = expected_language != reported_language
    return Evaluation(
        wer=words.rate,
        cer=chars.rate,
        words=words,
        characters=chars,
        missing_words=[ref_words[r] for k, r, _ in word_ops if k == "delete"],
        extra_words=[hyp_words[h] for k, _, h in word_ops if k == "insert"],
        substituted=[(ref_words[r], hyp_words[h]) for k, r, h in word_ops if k == "substitute"],
        language_expected=expected_language,
        language_reported=reported_language,
        language_error=language_error,
        timestamp_deviation=timestamp_deviation(reference_words, hypothesis_words) if reference_words else None,
    )
