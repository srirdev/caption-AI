import threading
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from app import transcription_service as service
from app.transcriber import TranscribedWord, TranscribedSegment, Transcription
from app.engines.whisper_engine import to_engine_result


def candidate(speed, text, confidence, duration=3):
    word = TranscribedWord(text, 0, duration, confidence)
    segment = TranscribedSegment(0, duration, text, [word])
    transcript = Transcription("ta", None, "mixed", duration, [segment])
    return speed, to_engine_result(transcript, 0), transcript


class MultiSpeedTests(unittest.TestCase):
    def test_audio_preparation_preserves_original_media(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root) / "original.mp4"
            source.write_bytes(b"keep me")
            work = Path(root) / "job"
            work.mkdir()
            with patch.object(service, "extract_audio"), patch.object(service, "analyze_audio"):
                service.prepare_audio(work, source, False, threading.Event())
            self.assertEqual(source.read_bytes(), b"keep me")

    def test_runaway_letters_do_not_win_on_confidence(self):
        for loop in ("a" + "n" * 90, "அ" + "ன்" * 40):
            clean = candidate(1, "And athu mattum illa", .82)
            self.assertIs(service.select_pass([candidate(.5, loop, .99), clean]), clean)

    def test_prompt_echo_needs_low_confidence_and_impossible_rate(self):
        caption = dict(text="one two three four five", start=0, end=.45,
                       words=[{"probability": .15}] * 5)
        self.assertTrue(service.prompt_echo(caption, caption["text"]))
        self.assertFalse(service.prompt_echo(caption, "different prompt"))
        self.assertFalse(service.prompt_echo(dict(caption, end=3), caption["text"]))
        self.assertFalse(service.prompt_echo(dict(caption, words=[{"probability": .9}] * 5), caption["text"]))

    def test_coverage_and_names(self):
        short = candidate(1, "test", .99, .3)
        named = candidate(.75, "Marvel", .86)
        other = candidate(.5, "marol", .9)
        self.assertIs(service.select_pass([short, named, other], "Marvel"), named)

    def test_two_matching_votes_required(self):
        selected = candidate(1, "marol", .4)[2]
        good = candidate(.75, "Marvel", .92)[2]
        different = candidate(.5, "test", .9)[2]
        self.assertEqual(service.correct_by_agreement(selected, [good, different]), 0)
        self.assertEqual(service.correct_by_agreement(selected, [good, good]), 1)
        self.assertEqual(selected.segments[0].words[0].text, "Marvel")

    def test_agreement_preserves_selected_punctuation_and_timing(self):
        selected = candidate(1, " marol!", .4)[2]
        votes = [candidate(.75, "Marvel,", .92)[2], candidate(.5, "marvel", .8)[2]]
        self.assertEqual(service.correct_by_agreement(selected, votes), 1)
        word = selected.segments[0].words[0]
        self.assertEqual((word.text, word.start, word.end), (" Marvel!", 0, 3))
        self.assertEqual(selected.segments[0].text, "Marvel!")
        self.assertIsNone(word.probability)

    def test_mixed_keyword_boundaries(self):
        for text, keyword in [("Chennaiக்கு", "Chennai"), ("சென்னை", "சென்னை")]:
            named = candidate(1, text, .8)
            other = candidate(.75, "wrong", .9)
            self.assertIs(service.select_pass([other, named], keyword), named)

    def test_split_word_needs_prefix_and_close_alignment(self):
        selected = candidate(1, " Count", .9, .2)[2]
        segment = selected.segments[0]
        segment.words.append(TranscribedWord(" One.", .2, .4, .35))
        segment.end = .4
        for text, duration in [("Counter", .55), ("Something", .4)]:
            wrong = candidate(.75, text, .95, duration)[2]
            self.assertEqual(service.correct_by_agreement(selected, [wrong, wrong]), 0)
        good = candidate(.75, "Countdown", .95, .4)[2]
        self.assertEqual(service.correct_by_agreement(selected, [good, good]), 1)
        self.assertEqual(segment.words, [TranscribedWord(" Countdown.", 0, .4, None)])

    def test_unassigned_character_can_be_repaired_by_agreement(self):
        selected = candidate(1, "\u0ba6ிடீர்", .8)[2]
        good = candidate(.75, "திடீர்", .9)[2]
        self.assertEqual(service.correct_by_agreement(selected, [good, good]), 1)
        self.assertEqual(selected.segments[0].text, "திடீர்")

    def test_weaker_merge_vote_requires_matching_next_word(self):
        selected = candidate(1, " Book", .9, .2)[2]
        segment = selected.segments[0]
        segment.words.extend([TranscribedWord(" she", .2, .4, .3), TranscribedWord(" here", .4, .6, .9)])
        strong = candidate(.75, "Bookshelf", .9, .4)[2]
        weak = candidate(.5, "bookshelf", .45, .23)[2]
        neighbor = TranscribedWord(" there", .23, .6, .9)
        weak.segments[0].words.append(neighbor)
        self.assertEqual(service.correct_by_agreement(selected, [strong, weak]), 0)
        neighbor.text = " here"
        self.assertEqual(service.correct_by_agreement(selected, [strong, weak]), 1)
        self.assertEqual(segment.text, "Bookshelf here")

    @patch.object(service, "prepare_audio", return_value=(Path("sample.wav"), {"duration": 3, "warnings": []}))
    @patch.object(service, "tempo_audio", side_effect=lambda path, speed, cancel: speed)
    @patch.object(service.FasterWhisperTranscriber, "transcribe")
    def test_restore_source_times(self, decode, tempo, prepare):
        decode.side_effect = lambda speed, *args, **kwargs: candidate(
            speed, "Hello", .98 if speed == .75 else .6, 3 / speed)[1:]
        job = SimpleNamespace(work_dir=Path("."), cancel_event=threading.Event())
        result = service.run_transcription(job, Path("sample.mp4"), None, "mixed-latin",
                                           service.TranscriptionOptions(profile="high", reviewed=False, inspector=False),
                                           lambda *args: None)
        self.assertEqual(decode.call_count, 3)
        self.assertEqual(result["decoding"]["selected_speed"], .75)
        self.assertEqual(result["duration"], 3)
        self.assertEqual(result["captions"][0]["words"][0]["end"], 3)

    @patch.object(service, "prepare_audio", return_value=(Path("sample.wav"), {"duration": 3, "warnings": []}))
    @patch.object(service, "tempo_audio", side_effect=lambda path, speed, cancel: speed)
    @patch.object(service.FasterWhisperTranscriber, "transcribe")
    def test_english_check_cannot_replace_the_transcript(self, decode, tempo, prepare):
        job = SimpleNamespace(work_dir=Path("."), cancel_event=threading.Event())
        for failed in [True, False]:
            def run(speed, language, settings, cancelled, on_progress):
                on_progress(1)
                if language == "en":
                    self.assertEqual(speed, Path("sample.wav"))
                    if failed:
                        return SimpleNamespace(status="failed"), None
                    return candidate(1, "unrelated", .99)[1:]
                return candidate(speed, "Hello", .8, 3 / speed)[1:]

            decode.side_effect = run
            options = service.TranscriptionOptions(profile="high", reviewed=False, keywords="Garden City", inspector=False)
            result = service.run_transcription(job, Path("sample.mp4"), None, "mixed-latin", options,
                                               lambda *args: None)
            self.assertEqual(job.progress, 1)
            self.assertEqual(result["decoding"]["english_checked"], not failed)
            self.assertEqual(result["captions"][0]["text"], "Hello")
            self.assertEqual(bool(result["warnings"]), failed)
