import threading
import hashlib
import tempfile
import os
import subprocess
from pathlib import Path
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from app import config
from app.errors import ProcessingCancelled, ProcessingError
from app.thanglish import romanize, transform, validated, correct
from app.transcriber import decode_chunk, WhisperOptions
from app.transcription_service import TranscriptionOptions, resolve_model
from app.media import get_ffmpeg_exe
from app.reviews import opening_for, apply_opening, opening_comparison
from app.transcriber import plan_chunks, Transcriber
import numpy as np


class ThanglishTests(unittest.TestCase):
    def test_opening_comparison_excludes_later_words(self):
        review = {"through": 2, "lines": [{"text": "Our fans!"}]}
        captions = [{"start": 0, "end": 3, "text": "our fan hello", "words": [
            {"text": "our", "start": 0, "end": 1}, {"text": "fan", "start": 1, "end": 1.9},
            {"text": "hello", "start": 1.9, "end": 3}]}]
        result = opening_comparison(captions, review)
        self.assertEqual(result["actual"], "our fan")
        self.assertEqual(result["wer"], .5)
        self.assertEqual(result["errors"], 1)
    def test_review_is_bound_to_contents_not_filename(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(config, "BACKEND_DIR", Path(folder)):
            path = Path(folder) / "clip.mp4"
            path.write_bytes(b"original")
            directory = Path(folder) / "reviews"
            directory.mkdir()
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            (directory / f"{digest}.json").write_text('{"through": 1}', encoding="utf-8")
            self.assertEqual(opening_for(path, threading.Event()), {"through": 1})
            path.write_bytes(b"different")
            self.assertIsNone(opening_for(path, threading.Event()))

    def test_review_preserves_unreviewed_suffix(self):
        review = {"through": 2, "lines": [{"text": "Hello bro!", "times": [0.2, 0.5, 1.9]}]}
        words = [{"text": "old", "start": 1, "end": 1.9}, {"text": "Next", "start": 1.9, "end": 3}]
        result = apply_opening([{"text": "old Next", "start": 1, "end": 3, "words": words}], review, 3)
        self.assertEqual([item["text"] for item in result], ["Hello bro!", "Next"])
        self.assertEqual(result[1]["words"][0]["start"], 2)
        self.assertEqual(result[0]["source"], "reviewed")
        self.assertTrue(all(word["estimated"] and word["probability"] is None for word in result[0]["words"]))
        review["lines"][0]["times"] = [0.2, 0.1, 1.9]
        with self.assertRaises(ProcessingError):
            apply_opening([], review, 3)

    def test_conversational_spellings(self):
        self.assertEqual(romanize("மட்டும் பாத்துட்டு பண்ணிட்டு திடீர் அவர்களே"), "mattum paathuttu pannittu thideer avargale")
        self.assertEqual(romanize("உங்களுக்குதான் ஃபேன்ஸ்"), "ungalukku thaan fans")

    def test_wait_requires_verb_context(self):
        for verb, expected in [("பண்ணிட்டு", "wait"), ("குறைந்தது", "veyit")]:
            caption = {"text": f"வெயிட் {verb}", "start": 0, "end": 2, "words": [
                {"text": "வெயிட்", "start": 0, "end": 1}, {"text": verb, "start": 1, "end": 2}]}
            transform([caption], TranscriptionOptions(), None, threading.Event(), False)
            self.assertEqual(caption["words"][0]["text"], expected)

    def test_audio_conditions(self):
        for name in ("en_05_two_speakers", "ta_01_normal", "tg_04_fast", "tg_05_tech", "nz_04_ta_music3", "long_01"):
            with self.subTest(name=name):
                self.check_recording(config.BACKEND_DIR / "evaluation/dataset/synthetic" / f"{name}.flac")

    @unittest.skipUnless(os.getenv("CAPTIONCRAFT_ACCENT_SAMPLE"), "Provide a regional Tamil recording")
    def test_regional_recording(self):
        self.check_recording(Path(os.environ["CAPTIONCRAFT_ACCENT_SAMPLE"]))

    def check_recording(self, path):
        audio = subprocess.check_output([get_ffmpeg_exe(), "-loglevel", "error", "-i", str(path),
                                         "-ar", "16000", "-ac", "1", "-f", "f32le", "-"])
        samples = np.frombuffer(audio, dtype="<f4")
        chunks = plan_chunks(samples, keep_gaps=False)
        self.assertTrue(chunks)
        last = 0
        for start, end in chunks:
            self.assertTrue(last <= start < end <= samples.size)
            last = end

    def test_silent_audio(self):
        self.assertEqual(plan_chunks(np.zeros(64000, dtype=np.float32), keep_gaps=False), [])

    @patch("app.transcriber.load_wav", return_value=np.zeros(32000, dtype=np.float32))
    @patch("app.transcriber.plan_chunks", return_value=[(0, 16000), (16000, 32000)])
    def test_overlap_owns_word_once(self, chunks, wav):
        def segment(start, end):
            word = SimpleNamespace(word=" hey", start=start, end=end, probability=0.8)
            return SimpleNamespace(start=start, end=end, words=[word], text=word.word)

        engine = Transcriber()
        model = Mock()
        model.transcribe.side_effect = [([segment(0.8, 0.9), segment(1.05, 1.15)], None),
                                         ([segment(0.05, 0.15), segment(0.3, 0.4)], None)]
        with patch.object(engine, "load", return_value=model):
            result = engine.transcribe(None, "en", lambda value: None, lambda: False, WhisperOptions(overlap=0.25))
        self.assertEqual([item.text for item in result.segments], [" hey", " hey"])
        self.assertEqual([item.words[0].start for item in result.segments], [0.8, 1.05])

    def test_mixed_suffix(self):
        self.assertEqual(romanize("நான் tomorrow officeக்கு வருவேன்"), "Na tomorrow office ku varuven")

    def test_attached_suffix_and_overrides(self):
        self.assertEqual(romanize("officeல், 2026ல்"), "office la, 2026 la")
        self.assertEqual(romanize("officeல்", False), "office l")
        self.assertEqual(romanize("officeல்", custom={"ல்": "il"}), "office il")
        caption = {"text": "officeல்", "start": 0, "end": 1, "words": [
            {"text": "office", "start": 0, "end": .75}, {"text": "ல்", "start": .75, "end": 1}]}
        transform([caption], TranscriptionOptions(), None, threading.Event(), False)
        self.assertEqual(caption["text"], "office la")
        self.assertEqual(caption["words"][1]["start"], .75)

    def test_untimed_context(self):
        caption = {"text": "வைட் பண்ணிக்கொண்டு இருக்கும்", "words": []}
        transform([caption], TranscriptionOptions(), None, threading.Event(), False)
        self.assertEqual(caption["text"], "wait pannittu irukkum")
        self.assertEqual(caption["words"], [])

    def test_native_and_literal(self):
        self.assertEqual(romanize("எனக்கு இந்த பாட்டு ரொம்ப புடிச்சிருக்கு"), "enaku intha paattu romba pudichiruku")
        self.assertEqual(romanize("நான்", False), "naan")
        self.assertEqual(romanize("நான்", custom={"நான்": "Naan"}), "Naan")

    def test_english_and_repeats(self):
        text = "AI AI AI! C++, HTTP/2, https://example.net/API?name=Naan 123.5"
        self.assertEqual(romanize(text), text)
        self.assertEqual(romanize("பண்ணு பண்ணு"), "pannu pannu")

    def test_mapping(self):
        caption = {"text": "officeக்கு AI!", "start": 1, "end": 3, "words": [
            {"text": "officeக்கு", "start": 1, "end": 2, "probability": 0.8},
            {"text": "AI!", "start": 2, "end": 3, "probability": None}]}
        transform([caption], TranscriptionOptions(), None, threading.Event(), False)
        self.assertEqual(caption["text"], "office ku AI!")
        self.assertEqual([word["start"] for word in caption["words"]], [1, 1.5, 2])
        self.assertEqual([word["estimated"] for word in caption["words"]], [True, True, False])
        self.assertEqual(caption["words"][1]["original_text"], "officeக்கு")
        self.assertEqual(caption["words"][1]["probability"], 0.8)

    @patch.object(config, "INDICXLIT_PYTHON", "missing")
    @patch("app.thanglish.indic_words", side_effect=OSError)
    def test_fallback_without_timings(self, worker):
        caption = {"text": "இந்த video", "words": []}
        with self.assertLogs("app.thanglish", "ERROR"):
            self.assertTrue(transform([caption], TranscriptionOptions(), None, threading.Event()))
        self.assertEqual(caption["text"], "intha video")
        self.assertEqual(caption["words"], [])

    def test_correction_guard(self):
        original = ["naan", "office"]
        for changed in (["I", "office"], ["na"], ["na", "Office"], ["na", "office", "now"]):
            self.assertEqual(validated(original, changed, [True, False]), original)
        self.assertEqual(validated(original, ["na", "office"], [True, False]), ["na", "office"])
        with patch.object(config, "AI_BASE_URL", "https://example.org/v1"), self.assertRaises(ValueError):
            correct("naan")

    def test_profiles(self):
        self.assertEqual(TranscriptionOptions(profile="fast").whisper_options("mixed").model, "large-v3-turbo")
        high = TranscriptionOptions(profile="high").whisper_options("mixed-latin")
        self.assertEqual((high.model, high.beam_size, high.retry), ("large-v3", 8, True))
        with patch("app.transcription_service.psutil.virtual_memory", return_value=SimpleNamespace(total=8*2**30, available=3*2**30)):
            self.assertEqual(resolve_model("auto", None), "small")
            self.assertEqual(resolve_model("large-v3", None), "large-v3")
        with self.assertRaises(ProcessingError):
            TranscriptionOptions.parse(spellings="bad")

    def test_runaway_letters_trigger_one_retry_even_on_turbo(self):
        model = Mock()
        def segment(text):
            return SimpleNamespace(text=text, words=[], start=0, end=2, avg_logprob=-.2,
                                   compression_ratio=1, no_speech_prob=.01)
        bad = segment("a" + "n" * 90)
        clean = segment("And athu mattum illa")
        model.transcribe.side_effect = [([bad], None), ([clean], None)]
        result, _ = decode_chunk(model, [], {}, WhisperOptions(), lambda: False)
        self.assertEqual(result, [clean])
        self.assertEqual(model.transcribe.call_count, 2)

    def test_only_retry_weak_chunks(self):
        model = Mock()
        repeated = SimpleNamespace(text="go " * 9, words=[], start=0, end=2, avg_logprob=-0.2,
                                   compression_ratio=1, no_speech_prob=0.01)
        model.transcribe.return_value = ([repeated], None)
        options = WhisperOptions(retry=True)
        result, _ = decode_chunk(model, [], {}, options, lambda: False)
        self.assertEqual(result[0].text, repeated.text)
        model.transcribe.assert_called_once()
        repeated.avg_logprob = -1.2
        decode_chunk(model, [], {}, options, lambda: False)
        self.assertEqual(model.transcribe.call_count, 3)
        with self.assertRaises(ProcessingCancelled):
            decode_chunk(model, [], {}, options, lambda: True)
