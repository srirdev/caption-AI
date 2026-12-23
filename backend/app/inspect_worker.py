"""Isolate llama.cpp from Whisper's native libraries and release RAM after inspection."""

import json
import sys
from contextlib import closing
from pathlib import Path


def main(runtime, weights, source, target):
    sys.path.insert(0, runtime)
    from llama_cpp import Llama, LlamaGrammar

    tasks = json.loads(Path(source).read_text(encoding="utf-8"))
    decisions = []
    with closing(Llama(model_path=weights, n_ctx=2048, n_threads=6, verbose=False)) as model:
        for system, sample, count in tasks:
            grammar = LlamaGrammar.from_string("root ::= " + " ".join(["[01]"] * count), verbose=False)
            response = model.create_chat_completion(
                messages=[{"role": "system", "content": system},
                          {"role": "user", "content": json.dumps(sample, ensure_ascii=False)}],
                grammar=grammar, temperature=0, max_tokens=count + 1)
            decisions.append(response["choices"][0]["message"]["content"].strip())
    Path(target).write_text(json.dumps(decisions), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
