import threading
import unittest
from types import SimpleNamespace

from app.phrase_check import english_phrases, check_phrases
from app.thanglish import transform
from app.transcriber import TranscribedWord
from app.transcription_service import TranscriptionOptions


def track(text, confidence=.85, offset=0):
    words = [TranscribedWord(w, offset+i*.4, offset+(i+1)*.4, confidence)
             for i, w in enumerate(text.split())]
    return SimpleNamespace(segments=[SimpleNamespace(words=words)])


def sample(text):
    words = track(text, .45).segments[0].words
    return dict(start=0, end=words[-1].end, text=text, words=[vars(w) for w in words])


class PhraseChecks(unittest.TestCase):
    def test_repeated_code_switch_needs_distinct_times_and_a_name(self):
        caption = sample("Intha Gardon")
        phrases = english_phrases("Garden City")
        first = track("இந்த Garden")
        repeat = track("இந்த Garden", offset=6)
        self.assertEqual(check_phrases([caption], [first, first], phrases, ""), 0)
        self.assertEqual(check_phrases([caption], [first, repeat], phrases, "இந்த=Indha"), 0)
        self.assertEqual(check_phrases([caption], [first, repeat], phrases, ""), 1)
        transform([caption], TranscriptionOptions(), None, threading.Event(), False)
        self.assertEqual(caption["text"], "intha Garden")
        anchored = sample("இந்த Gardon")
        anchored["words"][0]["probability"] = None
        self.assertEqual(check_phrases([anchored], [first, repeat], phrases, ""), 1)
        self.assertNotIn("phrase_spelling", anchored["words"][0])
        self.assertEqual(anchored["words"][1]["phrase_spelling"], "Garden")

    def test_name_restores_spelling_without_losing_evidence(self):
        caption = sample("சூப்பர் ஸ்டார்!")
        phrases = english_phrases("Super Star, AI, தமிழ்")
        self.assertEqual(phrases, [("Super", "Star")])
        self.assertEqual(check_phrases([caption], [track("super star")], phrases, ""), 1)
        transform([caption], TranscriptionOptions(), None, threading.Event(), False)
        self.assertEqual(caption["text"], "Super Star!")
        self.assertEqual(caption["original_text"], "சூப்பர் ஸ்டார்!")
        self.assertEqual(caption["words"][1]["start"], .4)
        self.assertIsNone(caption["words"][0]["probability"])

    def test_no_keyword_injection(self):
        phrases = english_phrases("Super Star")
        for text, evidence, spellings in [
            ("சூப்பர் ஸ்டார்", track("Super Star", offset=1), ""),
            ("சூப்பர் ஸ்டார்", track("Super Star", .1), ""),
            ("சூப்பர் ஸ்டார்", track("Super Star"), "ஸ்டார்=Staar"),
            ("வணக்கம் நண்பா", track("Super Star"), ""),
            ("சூப்பர் ஸ்டார்", track("Super Moon"), ""),
        ]:
            self.assertEqual(check_phrases([sample(text)], [evidence], phrases, spellings), 0)

    def test_weak_english_name_needs_context(self):
        phrases = english_phrases("Garden City")
        caption = sample("Gardon city.")
        self.assertEqual(check_phrases([caption], [track("Garden City")], phrases, ""), 1)
        transform([caption], TranscriptionOptions(), None, threading.Event(), False)
        self.assertEqual(caption["text"], "Garden city.")
        self.assertEqual(caption["words"][1]["probability"], .45)
        caption = sample("Gardon city.")
        caption["words"][0]["probability"] = .95
        self.assertEqual(check_phrases([caption], [track("Garden City")], phrases, ""), 0)
        self.assertEqual(check_phrases([sample("Gardon")], [track("Garden")], [("Garden",)], ""), 0)

    def test_spoken_contraction_preserves_timing_and_custom_choices(self):
        for spellings, expected in [("", "pannittu"), ("பண்ணிக்=Pannik", "Pannik kondu")]:
            caption = sample("பண்ணிக் கொண்டு")
            transform([caption], TranscriptionOptions(spellings=spellings), None, threading.Event(), False)
            self.assertEqual(caption["text"], expected)
            self.assertEqual(caption["words"][-1]["end"], .8)
            self.assertEqual(caption["original_text"], "பண்ணிக் கொண்டு")
