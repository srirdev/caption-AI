"""Offline, opt-in Large v3 adapter training on verified 16 kHz PCM WAV clips."""

import argparse
import json
import random
import subprocess
import sys
import unicodedata
import wave
from pathlib import Path


def read_audio(path):
    import numpy as np
    with wave.open(str(path), "rb") as stream:
        count = stream.getnframes()
        if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) != (16000, 1, 2) or not 0 < count <= 480000:
            raise ValueError(f"Expected mono PCM16, 16 kHz, <=30 s: {path}")
        samples = np.frombuffer(stream.readframes(count), dtype="<i2")
        if samples.size != count or not samples.any():
            raise ValueError(f"Truncated or silent: {path}")
        return samples.astype("float32") / 32768


def prepare(manifest, output):
    rows = []
    seen = set()
    for line in manifest.read_text(encoding="utf-8-sig").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        path = (manifest.parent / row["audio"]).resolve()
        text = " ".join(unicodedata.normalize("NFC", row["text"]).split())
        speaker = row["speaker"].strip().casefold()
        if not text or not speaker or path in seen or any(char.isalpha() and not char.isascii() for char in text):
            raise ValueError(f"Check duplicate audio, speaker or Romanized text: {path}")
        read_audio(path)
        seen.add(path)
        rows.append({"audio": str(path), "text": text, "speaker": speaker})
    speakers = sorted({row["speaker"] for row in rows})
    if len(speakers) < 2:
        raise ValueError("At least two distinct speakers required")
    random.Random(42).shuffle(speakers)
    held_out = set(speakers[:max(1, len(speakers) // 5)])
    output.mkdir(parents=True, exist_ok=False)
    for split in ("train", "validation"):
        subset = [row for row in rows if (row["speaker"] in held_out) == (split == "validation")]
        (output / f"{split}.json").write_text(json.dumps(subset, indent=2), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "train", "evaluate", "export"])
    parser.add_argument("directory", type=Path)
    parser.add_argument("--manifest", type=Path)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--checkpoint", type=Path)
    parser.add_argument("--epochs", type=int, default=3)
    parser.add_argument("--lr", type=float, default=1e-4)
    parser.add_argument("--rank", type=int, default=16)
    args = parser.parse_args()
    if args.action == "prepare":
        if not args.manifest:
            parser.error("--manifest required")
        return prepare(args.manifest, args.directory)
    if not args.base or not args.base.is_dir():
        parser.error("--base must be a local Whisper Large v3 Transformers directory")
    if args.action != "train" and not args.checkpoint:
        parser.error("--checkpoint required")
    if args.checkpoint and not args.checkpoint.is_dir():
        parser.error("Missing adapter directory")

    import torch
    from peft import LoraConfig, PeftModel, get_peft_model
    from transformers import WhisperForConditionalGeneration, WhisperProcessor

    torch.manual_seed(42)
    processor = WhisperProcessor.from_pretrained(args.base, language="ta", task="transcribe", local_files_only=True)
    model = WhisperForConditionalGeneration.from_pretrained(args.base, local_files_only=True)
    if args.checkpoint:
        model = PeftModel.from_pretrained(model, str(args.checkpoint), is_trainable=args.action == "train")
    else:
        model = get_peft_model(model, LoraConfig(r=args.rank, lora_alpha=2*args.rank, target_modules=["q_proj", "v_proj"]))
    if args.action == "export":
        merged = args.checkpoint / "merged"
        merged.mkdir(exist_ok=False)
        model.merge_and_unload().save_pretrained(merged)
        processor.save_pretrained(merged)
        converter = Path(sys.executable).parent / ("ct2-transformers-converter.exe" if sys.platform == "win32" else "ct2-transformers-converter")
        subprocess.run([str(converter), "--model", str(merged), "--output_dir", str(args.checkpoint / "ct2"),
                        "--copy_files", "tokenizer.json", "preprocessor_config.json", "--quantization", "float16"], check=True)
        return
    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)
    split = "train" if args.action == "train" else "validation"
    rows = json.loads((args.directory / f"{split}.json").read_text(encoding="utf-8"))

    def features(row):
        return processor.feature_extractor(read_audio(row["audio"]), sampling_rate=16000, return_tensors="pt").input_features.to(device)

    if args.action == "evaluate":
        import jiwer
        model.eval()
        with torch.inference_mode():
            hypotheses = [processor.batch_decode(model.generate(input_features=features(row), language="ta", task="transcribe"),
                                                  skip_special_tokens=True)[0] for row in rows]
        references = [row["text"] for row in rows]
        print(json.dumps({"wer": jiwer.wer(references, hypotheses), "cer": jiwer.cer(references, hypotheses), "predictions": hypotheses}))
        return
    model.train()
    optimizer = torch.optim.AdamW([param for param in model.parameters() if param.requires_grad], lr=args.lr)
    rng = random.Random(42)
    for epoch in range(1, args.epochs + 1):
        target = (args.checkpoint or args.directory) / f"epoch-{epoch}"
        target.mkdir(exist_ok=False)
        rng.shuffle(rows)
        for row in rows:
            labels = processor.tokenizer(row["text"], return_tensors="pt").input_ids[:, 1:].to(device)
            if labels.size(1) > model.config.max_target_positions:
                raise ValueError(f"Transcript too long: {row['audio']}")
            optimizer.zero_grad(set_to_none=True)
            loss = model(input_features=features(row), labels=labels, use_cache=False).loss
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            optimizer.step()
        model.save_pretrained(target)
        (target / "run.json").write_text(json.dumps(vars(args), default=str), encoding="utf-8")


if __name__ == "__main__":
    main()
