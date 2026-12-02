"""Builds the SYNTHETIC evaluation dataset (text-to-speech recordings).

Every reference transcript here is correct by construction: it is the exact
text the TTS voice was asked to speak. That makes it legitimate ground truth
for these files – but synthetic speech is cleaner than real speech, so
absolute error rates measured on it are optimistic. Add real recordings with
manually corrected transcripts (see evaluation/README.md) for real-world
numbers.

Voices:
  * Tamil, Tanglish, Indian English: Microsoft neural voices via the
    `edge-tts` CLI (online, free; installed separately, NOT an app dependency).
  * US English: the Windows built-in SAPI voices (offline).
Noise/music: generated (pink/brown noise, a synthetic chord track) and mixed
at a fixed SNR relative to the speech RMS.

Usage (from backend/):
  python scripts/build_synthetic_dataset.py --edge-tts <path to edge-tts.exe>
"""

import argparse
import json
import subprocess
import sys
import tempfile
import wave
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.media import get_ffmpeg_exe  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "evaluation" / "dataset" / "synthetic"
SR = 16000

# id, category, language, voice, rate, text, condition
ITEMS = [
    # --- English ---
    ("en_01_normal", "english", "en", "en-IN-PrabhatNeural", "+0%",
     "Welcome back to my channel. Today I will show you how to edit videos quickly on your phone without any expensive software.", None),
    ("en_02_fast", "english", "en", "en-IN-NeerjaNeural", "+35%",
     "Okay so first open the app, then tap the plus button, choose your clip, trim the beginning, add some music and export it in high quality.", None),
    ("en_03_slow", "english", "en", "sapi:Microsoft David Desktop", "-3",
     "Please speak slowly and clearly when you record your voice, because the microphone picks up every small sound in the room.", None),
    ("en_04_quiet", "english", "en", "en-IN-PrabhatNeural", "+0%",
     "The weather in Chennai was very hot this afternoon, so we stayed inside and watched an old movie with the family.", "quiet"),
    ("en_05_two_speakers", "english", "en", "dialogue", None, None, None),
    # --- Tamil ---
    ("ta_01_normal", "tamil", "ta", "ta-IN-PallaviNeural", "+0%",
     "வணக்கம் நண்பர்களே, இன்று நாம் சென்னையில் உள்ள ஒரு பழைய கோவிலுக்கு செல்கிறோம்.", None),
    ("ta_02_male", "tamil", "ta", "ta-IN-ValluvarNeural", "+0%",
     "காலையில் எழுந்தவுடன் ஒரு கப் காபி குடிப்பது எனக்கு மிகவும் பிடிக்கும்.", None),
    ("ta_03_fast", "tamil", "ta", "ta-LK-SaranyaNeural", "+30%",
     "இந்த ஊரில் மழை அதிகமாக பெய்வதால் சாலைகள் எல்லாம் தண்ணீரால் நிறைந்து இருக்கின்றன.", None),
    ("ta_04_slow", "tamil", "ta", "ta-MY-SuryaNeural", "-25%",
     "என் அம்மா செய்யும் சாம்பார் சாதம் உலகிலேயே மிகவும் சுவையானது.", None),
    ("ta_05_quiet", "tamil", "ta", "ta-IN-ValluvarNeural", "+0%",
     "நாளை காலை பத்து மணிக்கு பள்ளியில் ஒரு முக்கியமான கூட்டம் இருக்கிறது.", "quiet"),
    # --- Tanglish (Tamil script + English words in Latin script) ---
    ("tg_01_video", "tanglish", "mixed", "ta-IN-PallaviNeural", "+0%",
     "இன்னைக்கு நம்ம ஒரு புது video upload பண்ணப் போறோம், கண்டிப்பா like பண்ணுங்க.", None),
    ("tg_02_phone", "tanglish", "mixed", "ta-IN-ValluvarNeural", "+0%",
     "இந்த phone-ல camera quality ரொம்ப நல்லா இருக்கு, ஆனா battery சீக்கிரமா drain ஆகுது.", None),
    ("tg_03_office", "tanglish", "mixed", "ta-IN-PallaviNeural", "+0%",
     "Office-க்கு போறதுக்கு முன்னாடி நான் meeting notes எல்லாம் prepare பண்ணிட்டேன்.", None),
    ("tg_04_fast", "tanglish", "mixed", "ta-IN-ValluvarNeural", "+25%",
     "Weekend-ல நாங்க friends எல்லாரும் சேர்ந்து beach-க்கு trip போனோம், semma fun-ஆ இருந்துச்சு.", None),
    ("tg_05_tech", "tanglish", "mixed", "ta-LK-KumarNeural", "+0%",
     "இந்த software-ஐ install பண்ணின அப்புறம் computer-ஐ ஒரு தடவை restart பண்ணுங்க.", None),
    # --- Noisy / background music ---
    ("nz_01_en_pink10", "noisy", "en", "en-IN-NeerjaNeural", "+0%",
     "Our team is launching a new cooking series next week, and every episode will feature a different village recipe.", ("pink", 10)),
    ("nz_02_en_music5", "noisy", "en", "en-IN-PrabhatNeural", "+0%",
     "If you enjoyed this video, share it with your friends and leave a comment telling us what you want to see next.", ("music", 5)),
    ("nz_03_ta_brown5", "noisy", "ta", "ta-IN-PallaviNeural", "+0%",
     "கடற்கரையில் மாலை நேரத்தில் நடப்பது மனதுக்கு மிகவும் அமைதியாக இருக்கும்.", ("brown", 5)),
    ("nz_04_ta_music3", "noisy", "ta", "ta-IN-ValluvarNeural", "+0%",
     "இந்த புத்தகத்தை படித்த பிறகு என் வாழ்க்கை பற்றிய பார்வை முழுவதும் மாறியது.", ("music", 3)),
    ("nz_05_tg_cafe5", "noisy", "mixed", "ta-IN-PallaviNeural", "+0%",
     "இந்த restaurant-ல biryani taste பண்ணி பாருங்க, price கூட reasonable தான்.", ("cafe", 5)),
]

DIALOGUE = [
    ("sapi:Microsoft Zira Desktop", "Hi Arjun, did you finish the project report?"),
    ("sapi:Microsoft David Desktop", "Not yet, I am still waiting for the final numbers from the finance team."),
    ("sapi:Microsoft Zira Desktop", "Okay, please send it to me before the meeting tomorrow morning."),
]


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True, capture_output=True)


def to_16k(src: Path) -> np.ndarray:
    raw = subprocess.run([get_ffmpeg_exe(), "-v", "error", "-i", str(src), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         check=True, capture_output=True).stdout
    return np.frombuffer(raw, np.int16).astype(np.float32) / 32768.0


def synth(voice: str, rate: str | None, text: str, tmp: Path, edge_tts: str) -> np.ndarray:
    if voice.startswith("sapi:"):
        wav = tmp / "sapi.wav"
        name = voice[5:]
        ps = (f"Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
              f"$s.SelectVoice('{name}'); $s.Rate = {int(rate or 0)}; $s.SetOutputToWaveFile('{wav}'); "
              f"$s.Speak([Console]::In.ReadToEnd()); $s.Dispose()")
        subprocess.run(["powershell.exe", "-NoProfile", "-Command", ps], input=text.encode("utf-8"), check=True, capture_output=True)
        return to_16k(wav)
    mp3 = tmp / "edge.mp3"
    run([edge_tts, "--voice", voice, f"--rate={rate}", "--text", text, "--write-media", str(mp3)])
    return to_16k(mp3)


def speech_rms(x: np.ndarray) -> float:
    frames = x[: len(x) // 480 * 480].reshape(-1, 480)
    energy = np.sqrt(np.mean(frames**2, axis=1))
    active = energy[energy > energy.max() * 0.1]
    return float(np.sqrt(np.mean(active**2))) if len(active) else float(np.sqrt(np.mean(x**2)))


def noise(kind: str, n: int, rng: np.random.Generator) -> np.ndarray:
    t = np.arange(n) / SR
    if kind in ("pink", "brown", "cafe"):
        white = rng.standard_normal(n)
        spectrum = np.fft.rfft(white)
        f = np.fft.rfftfreq(n, 1 / SR)
        f[0] = 1
        shaped = np.fft.irfft(spectrum / (f ** (0.5 if kind != "brown" else 1.0)), n)
        if kind != "cafe":
            return shaped
        music = noise("music", n, rng)
        return shaped / np.std(shaped) + 0.7 * music / np.std(music)
    # Synthetic music: a I-vi-IV-V chord loop with a pulsing envelope and bass.
    chords = [(261.6, 329.6, 392.0), (220.0, 261.6, 329.6), (174.6, 220.0, 261.6), (196.0, 246.9, 293.7)]
    idx = (t // 1.0).astype(int) % 4
    sig = np.zeros(n)
    for k in range(3):
        freqs = np.array([c[k] for c in chords])[idx]
        sig += np.sin(2 * np.pi * np.cumsum(freqs) / SR)
    bass = np.sin(2 * np.pi * np.cumsum(np.array([c[0] / 2 for c in chords])[idx]) / SR)
    pulse = 0.55 + 0.45 * np.abs(np.sin(np.pi * 2 * t))
    return (sig + 0.8 * bass) * pulse


def save(path: Path, x: np.ndarray) -> None:
    x = np.clip(x, -1, 1)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes((x * 32767).astype(np.int16).tobytes())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--edge-tts", required=True, help="path to the edge-tts executable")
    args = parser.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(7)
    manifest = []
    pause = np.zeros(int(0.5 * SR), np.float32)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for item_id, category, language, voice, rate, text, condition in ITEMS:
            if voice == "dialogue":
                parts, texts = [], []
                for v, line in DIALOGUE:
                    parts += [synth(v, "0", line, tmp, args.edge_tts), pause]
                    texts.append(line)
                audio, text, voice = np.concatenate(parts), " ".join(texts), "Zira + David (2 speakers)"
            else:
                audio = synth(voice, rate, text, tmp, args.edge_tts)
            audio = np.concatenate([pause, audio, pause])
            note = None
            if condition == "quiet":
                audio = audio * 10 ** (-24 / 20)
                note = "speech attenuated by 24 dB"
            elif isinstance(condition, tuple):
                kind, snr = condition
                nz = noise(kind, len(audio), rng)
                nz *= speech_rms(audio) / (np.sqrt(np.mean(nz**2)) * 10 ** (snr / 20))
                audio = audio + nz
                peak = np.max(np.abs(audio))
                if peak > 0.98:
                    audio *= 0.98 / peak
                note = f"{kind} background at {snr} dB SNR"
            wav = OUT / f"{item_id}.wav"
            save(wav, audio)
            flac = wav.with_suffix(".flac")
            run([get_ffmpeg_exe(), "-v", "error", "-y", "-i", str(wav), "-c:a", "flac", str(flac)])
            wav.unlink()
            manifest.append({"id": item_id, "file": flac.name, "category": category, "language": language,
                             "reference": text, "synthetic": True, "voice": voice, "rate": rate, "condition": note,
                             "duration": round(len(audio) / SR, 2)})
            print(f"{item_id:22s} {len(audio) / SR:5.1f}s  {voice}")

        # A long recording (~3 min) for the long-recording test: concatenation of clean items.
        long_parts, long_text = [], []
        for entry in manifest:
            if entry["category"] in ("english", "tamil") and len(long_parts) < 24:
                long_parts += [to_16k(OUT / entry["file"]), pause]
                long_text.append(entry["reference"])
        long_audio = np.concatenate(long_parts * 2)
        save(OUT / "long_01.wav", long_audio)
        run([get_ffmpeg_exe(), "-v", "error", "-y", "-i", str(OUT / "long_01.wav"), "-c:a", "flac", str(OUT / "long_01.flac")])
        (OUT / "long_01.wav").unlink()
        manifest.append({"id": "long_01", "file": "long_01.flac", "category": "long", "language": "mixed",
                         "reference": " ".join(long_text * 2), "synthetic": True, "voice": "mixed",
                         "condition": "English and Tamil items concatenated twice", "duration": round(len(long_audio) / SR, 2)})
        print(f"long_01                {len(long_audio) / SR:5.1f}s")

    (OUT / "manifest.json").write_text(json.dumps({"synthetic": True, "items": manifest}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{len(manifest)} items -> {OUT / 'manifest.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
