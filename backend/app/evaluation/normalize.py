"""Text normalization used before scoring or comparing transcripts.

The goal is to ignore formatting that is not a speech-recognition error,
without hiding real errors. Rules (applied in order):

  1. Unicode NFC – canonical composition, so visually identical Tamil
     sequences compare equal.
  2. Remove invisible format characters: ZWJ (U+200D), ZWNJ (U+200C),
     ZWSP (U+200B), BOM (U+FEFF). In Tamil these only affect rendering.
  3. Case-fold Latin letters (Tamil has no case).
  4. Delete apostrophes inside words (don't → dont, Kerala's → keralas).
  5. Replace every other punctuation mark (Unicode category P*) and symbol
     (category S*) with a space, so "amazing." equals "amazing".
  6. Collapse whitespace.

Deliberately NOT normalized (these count as real errors):
  * Tamil vowel signs (Mc/Mn) and the pulli/virama (்) – they change the word.
  * Tamil written in Latin letters vs Tamil script – a script mismatch is an
    error against a reference in the other script (reported separately as a
    script difference in comparisons).
  * Numbers vs number words ("3" vs "three").
  * Fillers and repetitions ("um", "the the") – verbatim transcription is expected.

CER is computed over Unicode code points of the normalized text with single
spaces kept. For Tamil a consonant + vowel sign is two code points, so one
wrong vowel sign costs one character error (not a whole syllable).
"""

import re
import unicodedata

INVISIBLE = dict.fromkeys(map(ord, "​‌‍﻿"), None)
APOSTROPHES = re.compile(r"(?<=\w)['’ʼ](?=\w)")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFC", text or "").translate(INVISIBLE).casefold()
    text = APOSTROPHES.sub("", text)
    text = "".join(" " if unicodedata.category(ch)[0] in "PS" else ch for ch in text)
    return " ".join(text.split())


def normalize_tokens(text: str) -> list[str]:
    return normalize_text(text).split()


def display_tokens(text: str) -> list[tuple[str, str]]:
    """Original whitespace tokens paired with their normalized form (tokens that normalize to nothing are dropped)."""
    out = []
    for token in (text or "").split():
        norm = normalize_text(token)
        for part in norm.split():  # "well-known" -> "well", "known"
            out.append((token, part))
    return out
