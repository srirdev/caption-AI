import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from app import inspector
from app.transcription_service import TranscriptionOptions
from app.transcriber import TranscribedWord, TranscribedSegment, Transcription


class InspectorTests(unittest.TestCase):
    def setUp(self):
        self.options = TranscriptionOptions(keywords="Garden City")
        self.caption = {"text": "Garden Cty!", "source": "ai", "words": [
            dict(text="Garden", start=0, end=.5, probability=.92),
            dict(text="Cty!", start=.5, end=1, probability=.21)]}

    def decide(self, answer):
        def worker(command, *_):
            Path(command[-1]).write_text(json.dumps([answer, "0"]), encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory, patch.object(inspector, "available", return_value=True), \
                patch.object(inspector, "run_local", side_effect=worker):
            return inspector.inspect_captions([self.caption], self.options, Path(directory), threading.Event())

    def test_preserves_timing_and_punctuation(self):
        self.assertEqual(self.decide("1")["changed"], 1)
        self.assertEqual(self.caption["text"], "Garden City!")
        word = self.caption["words"][1]
        self.assertEqual((word["start"], word["end"], word["before_inspection"]), (.5, 1, "Cty!"))
        self.assertIsNone(word["probability"])

    def test_line_review_without_vocabulary_or_word_timing(self):
        lines = [dict(source="ai", text=f"line {i}", words=[]) for i in range(7)]
        lines.insert(1, dict(source="reviewed", text="protected", words=[]))
        def worker(command, *_):
            tasks = json.loads(Path(command[-2]).read_text())
            self.assertEqual([task[1] for task in tasks], [f"line {i}" for i in range(7)])
            Path(command[-1]).write_text(json.dumps([*'010000', "unexpected output"]))
        with tempfile.TemporaryDirectory() as directory, patch.object(inspector, "available", return_value=True), \
                patch.object(inspector, "run_local", side_effect=worker):
            report = inspector.inspect_captions(lines, TranscriptionOptions(), Path(directory), threading.Event())
        self.assertEqual(report["status"], "incomplete")
        self.assertEqual((report["lines_checked"], report["lines_flagged"]), (6, 1))
        self.assertEqual([c["text"] for c in lines if c.get("inspection_flag")], ["line 1"])

    def test_no_silent_success_when_model_missing(self):
        with patch.object(inspector, "available", return_value=False):
            result = inspector.inspect_captions([self.caption], TranscriptionOptions(), Path("."), threading.Event())
        self.assertEqual(result["status"], "unavailable")
        self.assertEqual(result["lines_checked"], 0)

    def test_rejects_rewrites(self):
        for answer in ["0", "1 and add more words", "Garden City!", None]:
            self.assertEqual(self.decide(answer)["changed"], 0)
            self.assertEqual(self.caption["text"], "Garden Cty!")

    def test_protected_words(self):
        for override in [dict(probability=.95), dict(estimated=True), dict(probability=None)]:
            with patch.dict(self.caption["words"][1], override):
                self.assertFalse(list(inspector.candidates([self.caption], self.options)))
        self.caption["source"] = "reviewed"
        self.assertFalse(list(inspector.candidates([self.caption], self.options)))

    def test_alternative_needs_time_and_confidence(self):
        self.caption["text"] = "Garden movis!"
        self.caption["words"][1]["text"] = "movis!"
        word = TranscribedWord("movies", .5, 1, .9)
        track = Transcription("ta", None, "mixed", 1, [TranscribedSegment(.5, 1, "movies", [word])])
        self.assertEqual(list(inspector.candidates([self.caption], self.options, [track]))[0][2], "movies!")
        word.start = .9
        self.assertFalse(list(inspector.candidates([self.caption], self.options, [track])))
