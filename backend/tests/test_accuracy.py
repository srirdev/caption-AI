"""Unit tests for normalization, metrics, timestamp sanitizing, captions and transcription defaults.

Run from backend/:  .venv\\Scripts\\python -m unittest discover -s tests -v
"""

import unittest

from app.engines.base import EngineResult, EngineSegment, EngineWord, failed, script_profile
from app.evaluation.metrics import align, edit_counts, evaluate, timestamp_deviation
from app.evaluation.normalize import normalize_text, normalize_tokens
from app.transcriber import TranscribedWord, sanitize_words


class NormalizeTests(unittest.TestCase):
    def test_punctuation_and_case_are_ignored(self):
        self.assertEqual(normalize_text("Welcome back, to MY channel!"), "welcome back to my channel")

    def test_apostrophes_join_words(self):
        self.assertEqual(normalize_tokens("Don't stop, Kerala's views"), ["dont", "stop", "keralas", "views"])

    def test_invisible_joiners_removed_but_tamil_marks_kept(self):
        self.assertEqual(normalize_text("வணக்கம்‍"), "வணக்கம்")
        # Dropping the pulli (்) changes the word and must remain an error.
        self.assertNotEqual(normalize_text("வணக்கம்"), normalize_text("வணக்கம"))

    def test_numbers_are_not_rewritten(self):
        self.assertEqual(normalize_tokens("3 apples"), ["3", "apples"])


class MetricsTests(unittest.TestCase):
    def test_perfect_match(self):
        e = evaluate("Hello world.", "hello world")
        self.assertEqual((e.wer, e.cer), (0.0, 0.0))

    def test_word_error_counts(self):
        # ref: a b c d ; hyp: a x c e f -> 1 substitution (b->x), 1 substitution (d->e), 1 insertion (f)
        e = evaluate("a b c d", "a x c e f")
        self.assertEqual((e.words.substitutions, e.words.deletions, e.words.insertions), (2, 0, 1))
        self.assertAlmostEqual(e.wer, 0.75)

    def test_missing_and_extra_words_listed(self):
        e = evaluate("do not forget to subscribe", "do forget to subscribe now")
        self.assertEqual(e.missing_words, ["not"])
        self.assertEqual(e.extra_words, ["now"])

    def test_empty_reference_gives_no_rate(self):
        self.assertIsNone(evaluate("", "anything").wer)

    def test_cer_counts_tamil_code_points(self):
        e = evaluate("வணக்கம்", "வணக்கம")  # one missing pulli
        self.assertEqual(e.characters.deletions, 1)
        self.assertEqual(e.wer, 1.0)

    def test_edit_counts_matches_alignment(self):
        ref, hyp = list("kitten"), list("sitting")
        ops = align(ref, hyp)
        expected = tuple(sum(1 for k, *_ in ops if k == kind) for kind in ("substitute", "delete", "insert"))
        self.assertEqual(edit_counts(ref, hyp), expected)
        self.assertEqual(sum(expected), 3)

    def test_language_error_only_when_reported(self):
        self.assertTrue(evaluate("a", "a", expected_language="ta", reported_language="en").language_error)
        self.assertIsNone(evaluate("a", "a", expected_language="ta", reported_language=None).language_error)

    def test_timestamp_deviation(self):
        ref = [{"text": "hello", "start": 0.0, "end": 0.5}, {"text": "world", "start": 0.6, "end": 1.0}]
        hyp = [{"text": "Hello", "start": 0.1, "end": 0.5}, {"text": "world.", "start": 0.6, "end": 1.2}]
        dev = timestamp_deviation(ref, hyp)
        self.assertEqual(dev["matched_words"], 2)
        self.assertAlmostEqual(dev["mean_start_error"], 0.05)
        self.assertIsNone(timestamp_deviation([], hyp))


def _result(engine, text, words=None, language=None, status="ok"):
    words = words or []
    seg = EngineSegment(words[0].start if words else None, words[-1].end if words else None, text, words)
    return EngineResult(engine=engine, model="m", status=status, text=text, language=language,
                        segments=[seg] if text else [], word_timestamps=bool(words)).to_dict()


class SanitizeWordsTests(unittest.TestCase):
    def test_small_overlap_is_clamped(self):
        words, ok = sanitize_words([TranscribedWord("a", 0.0, 0.5, 0.9), TranscribedWord("b", 0.48, 0.9, 0.9)], 10)
        self.assertTrue(ok)
        self.assertEqual(words[1].start, 0.5)

    def test_large_overlap_drops_segment_timing(self):
        words, ok = sanitize_words([TranscribedWord("a", 0.0, 0.9, 0.9), TranscribedWord("b", 0.3, 1.2, 0.9)], 10)
        self.assertFalse(ok)
        self.assertEqual(words, [])

    def test_reversed_or_nan_times_are_invalid(self):
        self.assertFalse(sanitize_words([TranscribedWord("a", 1.0, 0.5, 0.9)], 10)[1])
        self.assertFalse(sanitize_words([TranscribedWord("a", float("nan"), 0.5, 0.9)], 10)[1])

    def test_times_are_clamped_to_duration(self):
        words, ok = sanitize_words([TranscribedWord("a", 9.5, 10.4, 0.9)], 10)
        self.assertTrue(ok)
        self.assertEqual(words[0].end, 10)


class ScriptProfileTests(unittest.TestCase):
    def test_profile(self):
        p = script_profile("வணக்கம் hello")
        self.assertGreater(p["tamil"], 0)
        self.assertGreater(p["latin"], 0)


if __name__ == "__main__":
    unittest.main()


class CaptionBuildingTests(unittest.TestCase):
    def test_words_without_confidence_build_captions(self):
        # Words without a confidence must keep None, not crash or invent one.
        from app.captions import build_captions
        from app.transcriber import TranscribedSegment
        seg = TranscribedSegment(0.1, 0.9, "Hello world.", [TranscribedWord(" Hello", 0.1, 0.4, None), TranscribedWord(" world.", 0.5, 0.9, None)])
        captions = build_captions([seg], 2.0)
        self.assertEqual(captions[0]["text"], "Hello world.")
        self.assertIsNone(captions[0]["words"][0]["probability"])


class DefaultsTests(unittest.TestCase):
    """Evidence-based defaults (see evaluation/reports/synthetic-full.md)."""

    def test_auto_model_is_language_independent(self):
        from app import transcription_service as ts
        selected = ts.resolve_model("auto", None)
        self.assertIn(selected, ts.MODEL_PREFERENCES[1:])
        for language in ("ta", "mixed", "en", None):
            self.assertEqual(ts.resolve_model("auto", language), selected)
        self.assertEqual(ts.resolve_model("medium", "ta"), "medium")

    def test_mixed_uses_tamil_base_with_prompt(self):
        from app.transcription_service import TANGLISH_PROMPT, TranscriptionOptions
        mixed = TranscriptionOptions().whisper_options("mixed")
        self.assertEqual((mixed.mixed_base_language, mixed.initial_prompt), ("ta", TANGLISH_PROMPT))
        english = TranscriptionOptions().whisper_options("en")
        self.assertEqual((english.mixed_base_language, english.initial_prompt), (None, None))
        latin = TranscriptionOptions().whisper_options("mixed-latin")
        self.assertEqual((latin.mixed_base_language, latin.initial_prompt), ("ta", TANGLISH_PROMPT))

    def test_custom_words_lead_the_prompt(self):
        from app.transcription_service import MAX_KEYWORDS_CHARS, TANGLISH_PROMPT, TranscriptionOptions
        opts = TranscriptionOptions.parse(keywords=" Doomsday,marvel\n Marvel ,, Avengers  Endgame ")
        self.assertEqual(opts.keywords, "Doomsday, marvel, Avengers Endgame")
        self.assertEqual(opts.whisper_options("mixed").initial_prompt, f"{opts.keywords}. {TANGLISH_PROMPT}")
        self.assertEqual(opts.whisper_options("en").initial_prompt, f"{opts.keywords}.")
        self.assertLessEqual(len(TranscriptionOptions.parse(keywords=", ".join(f"word{i}" for i in range(100))).keywords), MAX_KEYWORDS_CHARS)


class ChunkPlanTests(unittest.TestCase):
    """Pause-aligned chunking (transcriber.plan_chunks) with a stubbed VAD."""

    SR = 16000

    def plan(self, regions_s, total_s, keep_gaps):
        from unittest import mock
        import numpy as np
        from app.transcriber import plan_chunks
        regions = [{"start": int(a * self.SR), "end": int(b * self.SR)} for a, b in regions_s]
        with mock.patch("faster_whisper.vad.get_speech_timestamps", return_value=regions):
            chunks = plan_chunks(np.zeros(int(total_s * self.SR), dtype=np.float32), keep_gaps)
        return [(a / self.SR, b / self.SR) for a, b in chunks]

    def test_groups_speech_at_pauses_up_to_limit(self):
        chunks = self.plan([(0.4, 3), (3.5, 8), (9, 12), (12.5, 16.3)], 20, keep_gaps=False)
        self.assertEqual(chunks, [(0.4, 8.0), (9.0, 16.3)])

    def test_long_pause_free_region_is_split(self):
        chunks = self.plan([(0, 40)], 40, keep_gaps=False)
        self.assertEqual(len(chunks), 3)
        self.assertTrue(all(b - a <= 15 for a, b in chunks))
        self.assertEqual((chunks[0][0], chunks[-1][1]), (0, 40))

    def test_keep_gaps_covers_whole_file(self):
        chunks = self.plan([(2, 5), (20, 24)], 30, keep_gaps=True)
        self.assertEqual(chunks[0][0], 0)
        self.assertEqual(chunks[-1][1], 30)
        self.assertTrue(all(prev[1] == cur[0] for prev, cur in zip(chunks, chunks[1:])))

    def test_no_speech(self):
        self.assertEqual(self.plan([], 10, keep_gaps=False), [])
        self.assertEqual(self.plan([], 10, keep_gaps=True), [(0, 10)])
