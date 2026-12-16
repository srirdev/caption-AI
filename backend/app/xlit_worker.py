import json
import sys
from pathlib import Path


def main(language, source, target):
    from ai4bharat.transliteration import XlitEngine

    engine = XlitEngine(src_script_type="indic", beam_width=10, rescore=False)
    results = {}
    for word in json.loads(Path(source).read_text(encoding="utf-8")):
        candidates = engine.translit_word(word, lang_code=language, topk=1)
        if candidates and isinstance(candidates, list):
            results[word] = candidates[0]
    Path(target).write_text(json.dumps(results), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
