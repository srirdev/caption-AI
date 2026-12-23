"""Install local inspection assets without changing the main environment."""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.inspector import RUNTIME, WEIGHTS


def download():
    from huggingface_hub import hf_hub_download
    WEIGHTS.parent.mkdir(parents=True, exist_ok=True)
    path = WEIGHTS if WEIGHTS.exists() else Path(hf_hub_download(
        "lmstudio-community/Qwen3-4B-Instruct-2507-GGUF", WEIGHTS.name,
        revision="4edb920b6f14e3b9284d4502a6485103d72cde05", local_dir=WEIGHTS.parent / "inspector-download"))
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if digest != "8cdb57cbb880d313736a9bc4e3d3d2485f145b5e19cf33783746e753e82641fc":
        raise ValueError("Qwen3 file verification failed")
    if path != WEIGHTS:
        path.rename(WEIGHTS)


def runtime():
    subprocess.run([sys.executable, "-m", "pip", "install", "--only-binary=:all:",
                    "--target", str(RUNTIME), "--extra-index-url",
                    "https://abetlen.github.io/llama-cpp-python/whl/cpu", "llama-cpp-python==0.3.18"], check=True)
    subprocess.run([sys.executable, "-c", "import llama_cpp; llama_cpp.llama_backend_init(); print(llama_cpp.__version__)"],
                   env={**os.environ, "PYTHONPATH": str(RUNTIME)}, check=True)


if __name__ == "__main__":
    if "--runtime-only" not in sys.argv:
        download()
    if "--model-only" not in sys.argv:
        runtime()
