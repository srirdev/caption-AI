"""Verify user-supplied English names against time-aligned Whisper passes."""

import re
import unicodedata
from collections import defaultdict
from difflib import SequenceMatcher

from .thanglish import romanize, TAMIL


def english_phrases(keywords):
    phrases = set()
    for item in keywords.split(","):
        phrase = tuple(item.strip().split())
        if (1 <= len(phrase) <= 5 and sum(map(len, phrase)) >= 5
                and all(re.fullmatch("[A-Za-z]+", part) for part in phrase)):
            phrases.add(phrase)
    return sorted(phrases, key=lambda phrase: (-len(phrase), phrase))


def _sounds(text):
    text = re.sub("[^a-z]", "", romanize(text).casefold())
    return re.sub(r"(.)\1+", r"\1", text).replace("ph", "f")


def _repeated_pairs(captions, tracks, phrases, protected):
    """A repeated Tamil word plus an English name can disambiguate a code switch."""
    names = {part.casefold() for phrase in phrases for part in phrase if len(part) >= 5}
    occurrences = defaultdict(list)
    for track in tracks:
        for segment in track.segments:
            for a, b in zip(segment.words, segment.words[1:]):
                pair = (a.text.strip(), b.text.strip())
                if (pair[1].casefold() in names and TAMIL.fullmatch(pair[0])
                        and pair[0] not in protected and (a.probability or 0) >= .75
                        and a.start < a.end <= b.start < b.end and b.start - a.end <= .15):
                    occurrences[pair].append((a.start, b.end))
    index = defaultdict(list)
    for pair, times in occurrences.items():
        if max(t[0] for t in times) - min(t[0] for t in times) < 2:
            continue
        for start, end in times:
            for second in range(int(start - .15), int(start + .15) + 1):
                index[second].append((pair, start, end))
    count = 0
    for caption in captions:
        for a, b in zip(caption["words"], caption["words"][1:]):
            if (any("phrase_spelling" in w or w["end"] <= w["start"] for w in (a, b))
                    or b["start"] - a["end"] > .15
                    or not re.fullmatch("[a-zA-Z]{4,}", b["text"])
                    or b.get("probability") is None or b["probability"] >= .65):
                continue
            for pair, start, end in index.get(int(a["start"]), []):
                anchor = a["text"] == pair[0]
                if not anchor and (not re.fullmatch("[a-zA-Z]{4,}", a["text"])
                                   or a.get("probability") is None or a["probability"] >= .65):
                    continue
                overlap = min(end, b["end"]) - max(start, a["start"])
                if abs(start - a["start"]) > .15 or overlap < .65 * (max(end, b["end"]) - min(start, a["start"])):
                    continue
                if all(SequenceMatcher(None, _sounds(w["text"]), _sounds(p)).ratio() >= .6
                       for w, p in zip((a, b), pair)):
                    if not anchor:
                        a["phrase_spelling"] = romanize(pair[0])
                    b["phrase_spelling"] = pair[1]
                    count += 1
                    break
    return count


def _evidence(tracks, phrases):
    """Index exact phrase occurrences without mixing words from different decodes."""
    index = defaultdict(list)
    names = {tuple(p.casefold() for p in phrase): phrase for phrase in phrases}
    lengths = {len(phrase) for phrase in phrases}
    for track_id, track in enumerate(tracks):
        for segment in track.segments:
            words = segment.words
            tokens = [w.text.strip().strip('.,!?"()').casefold() for w in words]
            for i in range(len(words)):
                for length in lengths:
                    phrase = names.get(tuple(tokens[i:i+length]))
                    if not phrase or length != len(phrase):
                        continue
                    group = words[i:i+length]
                    start, end = group[0].start, group[-1].end
                    if (end - start < 0.08 * length or end - start > 1.4 * length
                            or any(w.end <= w.start for w in group)
                            or any(b.start - a.end > 0.35 for a, b in zip(group, group[1:]))):
                        continue
                    score = sum(w.probability or 0 for w in group) / length
                    for second in range(int(start - .2), int(end) + 1):
                        index[second].append((phrase, start, end, track_id, score))
    return index


def check_phrases(captions, tracks, phrases, spellings, conversational=True):
    """Keep selected timings and source text. Never insert a name into a gap."""
    evidence = _evidence(tracks, phrases)
    protected = {unicodedata.normalize("NFC", p.strip().split("=")[0]) for p in spellings.split(",")}
    count = _repeated_pairs(captions, tracks, phrases, protected) if conversational else 0
    for caption in captions:
        words = caption["words"]
        for i, first in enumerate(words):
            if "phrase_spelling" in first:
                continue
            candidates = defaultdict(dict)
            for phrase, start, end, track, score in evidence[int(first["start"])]:
                group = words[i:i+len(phrase)]
                if len(group) != len(phrase) or abs(first["start"] - start) > .2:
                    continue
                last = group[-1]["end"]
                overlap = min(last, end) - max(first["start"], start)
                if overlap < .65 * (max(last, end) - min(first["start"], start)):
                    continue
                candidates[phrase][track] = score
            for phrase, votes in candidates.items():
                if max(votes.values()) < .65 and sum(v >= .4 for v in votes.values()) < 2:
                    continue
                group = words[i:i+len(phrase)]
                raw = [unicodedata.normalize("NFC", w["text"]) for w in group]
                if (any("phrase_spelling" in w for w in group)
                        or any(b["start"] - a["end"] > .25 for a, b in zip(group, group[1:]))
                        or any(w["end"] <= w["start"] for w in group)):
                    continue
                # Never discard suffixes or override saved spellings.
                matches = [re.fullmatch(r'(["(]*)([a-zA-Z]+|[\u0b80-\u0bff]+)([,.!?")]*)', t) for t in raw]
                if any(not m or m[2] in protected for m in matches):
                    continue
                changes = [(w, m, p) for w, m, p in zip(group, matches, phrase)
                           if m[2].casefold() != p.casefold()]
                if not changes:
                    continue
                # Latin lookalikes need a multiword context and weak original evidence.
                if any((w.get("probability") or 0) >= .9 if TAMIL.search(m[2]) else
                       (len(phrase) < 2 or w.get("probability") is None or w["probability"] >= .65
                        or SequenceMatcher(None, _sounds(m[2]), _sounds(p)).ratio() < .6)
                       for w, m, p in changes):
                    continue
                source = _sounds(" ".join(raw))
                target = _sounds(" ".join(phrase))
                similarity = SequenceMatcher(None, source, target).ratio()
                if not source or source[0] != target[0] or similarity < (.8 if len(phrase) == 1 else .65):
                    continue
                for word, match, part in changes:
                    word["phrase_spelling"] = match[1] + part + match[3]
                count += 1
                break
    return count
